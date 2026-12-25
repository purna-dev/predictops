import { useCallback, useEffect, useRef, useState } from "react";
export type Model = {
  version: number;
  source: string;
  active: boolean;
  predictions: number;
  mean_risk: number | null;
  pipeline: string;
  metrics: {
    rows: number;
    f1: number;
    precision: number;
    recall: number;
    train: number;
    test: number;
  };
};
export type SnapshotReview = {
  base_version: number;
  fingerprint: string;
  reuse: number | null;
  added: number;
  updated: number;
  removed: number;
  unchanged: number;
};
export type Score = {
  version: number;
  risk: number;
  effects: Record<string, number>;
};
export type Explanation = {
  mode: string;
  answer: string;
  references: { title: string; advice: string }[];
  prediction: Score;
};

export async function api<T>(
  path: string,
  body?: unknown,
  raw = false,
): Promise<T> {
  const headers = new Headers();
  const key = sessionStorage.getItem("predictops-key");
  if (key) headers.set("Authorization", "Bearer " + key);
  const upload = body instanceof FormData;
  if (body && !upload) headers.set("Content-Type", "application/json");
  const r = await fetch(path === "/health" ? path : "/api/v1/" + path, {
    headers,
    method: body ? "POST" : "GET",
    body: upload ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(30000),
  });
  if (!r.ok) {
    const d = (await r.json().catch(() => ({}))).detail;
    if (r.status === 401) window.dispatchEvent(new Event("need-key"));
    throw Error(
      typeof d === "string"
        ? d
        : d?.[0]?.msg || "Request failed (" + r.status + ")",
    );
  }
  return raw ? ((await r.text()) as T) : r.json();
}

export function useLive<T>(path: string, ms = 1800) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const tick = useRef(0);
  const refresh = useCallback(async () => {
    const n = ++tick.current;
    if (!path) return;
    try {
      const d = await api<T>(path);
      if (n === tick.current) {
        setData(d);
        setError("");
      }
    } catch (e) {
      if (n === tick.current) setError((e as Error).message);
    }
  }, [path]);
  useEffect(() => {
    setData(undefined);
    setError("");
    let stopped = false;
    let timer = 0;
    // Schedule after the previous poll finishes, even on slow connections.
    // A fixed interval can discard every response when latency exceeds ms.
    async function poll(first = false) {
      if (first || !document.hidden) await refresh();
      if (!stopped && ms) timer = window.setTimeout(poll, ms);
    }
    void poll(true);
    return () => {
      stopped = true;
      clearTimeout(timer);
      tick.current++;
    };
  }, [refresh, ms]);
  return { data, error, refresh };
}
export const pct = (num: number) => Math.round(num * 1000) / 10 + "%";
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const run = async (work: () => Promise<string | void>) => {
    setBusy(true);
    setNotice("");
    setFailed(false);
    try {
      setNotice((await work()) || "");
    } catch (e) {
      setNotice((e as Error).message);
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };
  return { busy, notice, failed, run };
}
