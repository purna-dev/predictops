"""End-to-end contracts against a fresh PostgreSQL database with pgvector."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from platform_api import main
from predictops import assistant
from predictops.model import sample


@pytest.fixture(scope="session")
def api():
    with TestClient(main.app, base_url="http://testserver/api/v1/") as client:
        yield client


def test_training_and_rollback(api):
    old = next(m for m in api.get("models").json() if m["active"])
    data = sample().splitlines()

    def upload(buf, name="test.csv"):
        return api.post("models/train", files={"file": (name, buf)})

    assert upload("bad,header").status_code == 422
    assert upload("\n".join(data + [data[-1]])).status_code == 422
    assert upload("\n".join([data[0]] + data[:0:-1])).json()["skipped"]
    rows = list(csv.reader(io.StringIO(sample())))
    rows[1][2] = "33"
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buf = BytesIO()
    workbook.save(buf)
    result = upload(buf.getvalue(), "test.xlsx").json()
    assert not result["skipped"]
    assert api.post(f"models/{old['version']}/activate").status_code == 200
    assert (
        next(m for m in api.get("models").json() if m["active"])["version"]
        == old["version"]
    )


def test_inference_and_retrieval(api, monkeypatch):
    body = {"distance_km": 23, "queue_depth": 45, "rain_mm": 15, "promised_min": 50}
    a = api.post("models/predict", json=body).json()
    assert 0 < a["risk"] <= 1 and len(a["effects"]) == 4
    assert (
        api.post("models/predict", json=dict(body, distance_km=-1)).status_code == 422
    )
    monkeypatch.delenv("LLM_MODEL", raising=False)
    result = api.post(
        "models/ask", json=dict(body, question="Why is the queue high?")
    ).json()
    assert result["mode"] == "local retrieval" and len(result["references"]) == 2
    monkeypatch.setenv("LLM_MODEL", "mock")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1")
    fallback = api.post(
        "models/ask", json=dict(body, question="What can change?")
    ).json()
    assert fallback["mode"] == "local fallback"

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "Check dispatch."}}]}

    monkeypatch.setattr(assistant.httpx, "post", lambda *a, **kw: Reply())
    llm = api.post("models/ask", json=dict(body, question="What can change?")).json()
    assert llm["mode"] == "language model" and llm["answer"] == "Check dispatch."


def test_snapshot_review_and_stale_training(api):
    def upload(path, data, **params):
        return api.post(
            "models/" + path, params=params, files={"file": ("orders.csv", data)}
        )

    def active():
        return next(m for m in api.get("models").json() if m["active"])["version"]

    before = active()
    source = sample().splitlines()
    unchanged = upload("preview", "\n".join([source[0], *reversed(source[1:])]))
    assert unchanged.status_code == 200
    assert unchanged.json()["reuse"] == before
    assert unchanged.json()["unchanged"] == 720

    # Replacing an ID removes one record and adds one. Editing its fields updates it.
    source[1] = source[1].replace("D00000", "replacement")
    cells = source[2].split(",")
    cells[2] = "42"
    source[2] = ",".join(cells)
    changed = "\n".join(source)
    comparison = upload("preview", changed).json()
    assert [comparison[k] for k in ("added", "updated", "removed", "unchanged")] == [
        1,
        1,
        1,
        718,
    ]
    assert comparison["reuse"] is None and active() == before
    review = {
        "base_version": comparison["base_version"],
        "reviewed": comparison["fingerprint"],
    }
    assert upload("train", sample(), **review).status_code == 409
    assert active() == before

    result = upload("train", changed, **review).json()
    assert not result["skipped"] and active() == result["version"]
    # A second open tab must not overwrite this operator's selection after a rollback.
    stale = upload("preview", changed).json()
    assert api.post(f"models/{before}/activate").status_code == 200
    conflict = upload(
        "train",
        changed,
        base_version=stale["base_version"],
        reviewed=stale["fingerprint"],
    )
    assert conflict.status_code == 409 and active() == before
    assert upload("preview", changed).json()["reuse"] == result["version"]


def test_invalid_upload_never_activates(api):
    start = api.get("models").json()
    lines = sample().splitlines()
    one_class = "\n".join([lines[0], *(r.rsplit(",", 1)[0] + ",0" for r in lines[1:])])
    bad_id = sample().replace("D00000", "bad\x00id")
    for data in (bad_id, one_class, b"hi", b"f" * (2 * 1024 * 1024 + 1)):
        for route in ("preview", "train"):
            reply = api.post(f"models/{route}", files={"file": ("orders.csv", data)})
            assert reply.status_code == 422
    assert api.get("models").json() == start


def test_simultaneous_identical_uploads_create_one_version(api):
    current = next(r["version"] for r in api.get("models").json() if r["active"])
    data = sample().replace("D00000", "concurrent-version")
    barrier = Barrier(4, timeout=12)

    def train(_):
        barrier.wait()
        return api.post("models/train", files={"file": ("orders.csv", data)}).json()

    with ThreadPoolExecutor(max_workers=4) as threads:
        replies = list(threads.map(train, range(4)))
    assert len({r["version"] for r in replies}) == 1
    assert sum(not r["skipped"] for r in replies) == 1
    assert api.post(f"models/{current}/activate").status_code == 200


def test_viewer_can_read_but_cannot_change_the_registry(api, monkeypatch):
    monkeypatch.setattr(main, "KEY", "operator")
    monkeypatch.setattr(main, "VIEW", "read")
    view = {"Authorization": "Bearer read"}
    assert api.get("models").status_code == 401
    current = next(m for m in api.get("models", headers=view).json() if m["active"])
    url = f"models/{current['version']}/activate"
    assert api.post(url, headers=view).status_code == 403
    assert (
        api.post(url, headers={"Authorization": "Bearer operator"}).status_code == 200
    )


def test_scoring_changes_with_delivery_promise_and_records_version(api):
    active = next(m for m in api.get("models").json() if m["active"])
    body = {"distance_km": 19, "queue_depth": 35, "rain_mm": 8, "promised_min": 60}
    baseline = api.post("models/predict", json=body).json()
    extended = api.post("models/predict", json={**body, "promised_min": 90}).json()
    assert baseline["risk"] > extended["risk"]
    assert baseline["version"] == extended["version"] == active["version"]
    after = next(m for m in api.get("models").json() if m["active"])
    assert after["predictions"] == active["predictions"] + 2
