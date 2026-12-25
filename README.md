# PredictOps

[![Verify PredictOps](https://github.com/purna-dev/predictops/actions/workflows/verify.yml/badge.svg)](https://github.com/purna-dev/predictops/actions/workflows/verify.yml)

**How does a delivery promise change the predicted risk of a delay?** Try a scenario, inspect its feature contributions, then train on a revised order history and compare model versions.

PredictOps is a standalone React, TypeScript and FastAPI application. It trains a scikit-learn classifier, stores versions in PostgreSQL, retrieves runbooks with pgvector and uses LangGraph to orchestrate optional language-model responses. The default workflow uses synthetic data and local retrieval. No cloud account or API key is required.

## Quick start

Install Git and Docker with Compose v2, then run these commands in PowerShell or a terminal.

```sh
git clone https://github.com/purna-dev/predictops.git
cd predictops
docker compose up --build -d --wait
docker compose ps
```

Open [the prediction console](http://127.0.0.1:8020) or [API explorer](http://127.0.0.1:8020/docs). Startup fits a model on 720 synthetic orders in a fresh database. Stop with `docker compose down`. Model versions persist in the named volume.

1. Select **Estimate risk** with the default inputs. Change the promise from 60 to 90 minutes and repeat. Watch the probability and signed contributions.
2. Select **Ask** and expand **Retrieved sources**. Compare the statistical score with the guidance from the runbooks.
3. Download **Sample CSV**. Upload the same file, then change one distance and repeat the preview. Follow the comparison and rollback exercise below.

## High-level design

```mermaid
flowchart TD
    UI["React console"] --> API["FastAPI"]
    API --> Train["Validate and compare"]
    Train --> Fit["Train or reuse"]
    Fit --> Registry[("PostgreSQL registry")]
    API --> Score["Score and explain"]
    Registry --> Score
    Score --> Graph["LangGraph"]
    Graph --> Docs[("pgvector runbooks")]
    Graph -. optional .-> Chat["Chat endpoint"]
```

## Low-level design

- [The API](predictops/api.py) separates read-only registry queries from scoring, training and activation. Predictions store the exact version used along with the score.
- [The training module](predictops/model.py) parses bounded snapshots, validates both time partitions and persists JSON parameters. A transaction-level advisory lock serializes registry writers. Identical concurrent submissions fit once.
- [The database](platform_api/schema.sql) enforces unique snapshot identities and a single active version. Activating an older model changes the pointer and preserves later versions.
- [The retrieval graph](predictops/assistant.py) searches a small operational knowledge base. With generation disabled, answers are assembled from the score and retrieved text. A provider failure also returns a local answer.
- [The console](web/src/predict.tsx) invalidates a preview after file selection or manual activation and passes the reviewed fingerprint back to the API. The data file is parsed again during training.

## Data contract

Download **Sample CSV** from the registry. The default dataset contains 720 generated rows with one-hour spacing. Use the following columns in order. Excel reads the first worksheet. Use literal values and UTC dates. Use synthetic or anonymized IDs because the version registry retains the normalized rows.

| Column | Allowed content |
| --- | --- |
| `order_id` | Unique, nonempty identifier up to 64 characters |
| `ordered_at` | ISO date-time. A missing timezone implies UTC |
| `distance_km` | 0–300 |
| `queue_depth` | 0–1,000 orders waiting at checkout time |
| `rain_mm` | 0–500 mm known at checkout |
| `promised_min` | 1–1,440 minutes agreed at checkout |
| `late` | 1 for late or 0 for on time, used only as the training label |

Accepts .csv and .xlsx up to 2 MiB and 50–5,000 rows. Both time partitions must contain both labels. Timestamps must be distinct across the split. An upload represents a complete snapshot. This version does not merge incremental data.

## Review a snapshot

Select **Sample CSV**, upload the downloaded file and select **Preview changes**. On a fresh database the result is 720 unchanged rows. Choose **Reuse model v1** to keep the original version. Change the distance on just one order to 42 km. Preview again and expect one updated row and 719 unchanged. Choose **Train model** to activate the new version. Select **Activate** on v1 to roll back.

The comparison uses order IDs as keys. Renaming an ID counts as one removal and one addition. The removed count describes missing IDs in the incoming full snapshot. Historical versions retain their rows. Reordering records leaves the comparison unchanged.

## How the pipeline works

1. Parse and validate, normalize timestamps and feature types, and sort by timestamp and order ID.
2. Compute a SHA-256 fingerprint of the canonical snapshot and the training module version. Uploading the same rows in another order reuses and activates the existing model. A data change or training module edit trains a new version on the next upload.
3. Fit a standard scaler and logistic regression on the oldest 80%. Evaluate the latest 20% without fitting on them. Persist the scaler parameters, coefficients and evaluation data in PostgreSQL as JSON.
4. Activate the version transactionally. Use **Activate** to roll back without retraining. Scores record the model version. The registry reports prediction counts, mean risk and the pipeline identifier. Mean risk is a monitor of model output. You need later ground truth to measure accuracy.
5. Use **Ask** to score the current inputs and retrieve two runbook excerpts with pgvector cosine distance over 256-dimensional hashed word features. A LangChain prompt and optional chat endpoint turn the evidence into an answer. Offline mode quotes the excerpts and score. Provider failures fall back to local retrieval.

## Check a result

On the generated sample, version one used 576 training rows and 144 evaluation rows. A local run gave precision 0.902, recall 0.793 and F1 0.844. With 19 km, 35 queued orders, 8 mm of rain and a 60-minute promise, the predicted risk was 77.8%. Changing only the promise to 90 minutes gave 2.7%. These are reproducible synthetic examples, with no evidence of accuracy on another business.

Each displayed contribution is a signed coefficient times a standardized feature. Positive contributions raise log odds relative to the baseline. They do not prove what caused a late delivery. The runbooks use lexical features, so exact terms work better than synonyms.

## Endpoints

| Method | Path under /api/v1/models | Use |
| --- | --- | --- |
| GET | /sample.csv | Download the reproducible sample |
| POST | /preview | Validate the multipart field `file` and return comparison counts, base version, fingerprint and possible reuse |
| POST | /train | Upload `file` to train or reuse a version. Supply `base_version` and `reviewed` as query parameters to guard the update |
| GET | Root | Version history and aggregate statistics |
| POST | /{version}/activate | Select a prior version |
| POST | /predict | Send the four numeric inputs as JSON |
| POST | /ask | Send the inputs and a question up to 400 characters |

The console passes the preview's `base_version` and fingerprint (as `reviewed`) to training. If a different version is active or the submitted file's normalized content changed, the API returns 409. Review again before retrying. For compatibility, a direct API call that omits both parameters still trains immediately. All writers share a transaction-level registry lock.

Configure `LLM_BASE_URL`, `LLM_MODEL` and optionally `LLM_API_KEY` on the API server. The base URL should include the provider's version prefix, if required. The client appends `/chat/completions`. The question, risk, feature contributions and excerpts leave the server only when this mode is enabled. No raw spreadsheet is sent in the prompt. Using the provider may incur charges.

Training is synchronous and bounded for a small demo. Before using business data, add retention controls, approval gates, independent evaluation, a background training queue and post-delivery label monitoring.

## Verify and operate

[GitHub Actions](.github/workflows/verify.yml) checks API contracts against PostgreSQL with pgvector, builds the container and runs [browser scenarios](tests/console_smoke.py) at 1360 and 390 pixels. The external provider is mocked in the API tests.

To run the [Python tests](tests/test_predictops.py), use Python 3.12, install `python -m pip install -r requirements.txt pytest`, set `DATABASE_URL` to a disposable PostgreSQL 16 database with pgvector and run `python -m pytest -q`. Use a fresh database because the tests activate model versions.

For troubleshooting, check [health](http://127.0.0.1:8020/health) and `docker compose logs --tail=80 api db`. Compose publishes the API on loopback. For a separate environment use the Dockerfile, private connection credentials and a strong `OPERATOR_TOKEN`. With this key configured, a distinct optional `VIEWER_TOKEN` grants GET access. Before public use, add identity, ingress limits, retention rules, backups and monitoring. Uploaded data remains in the registry. Use synthetic or de-identified orders.

PredictOps was adapted from [LastUnit](https://github.com/purna-dev/lastunit) and runs independently. Use a dedicated database for this project.
