import { DependencyList, useCallback, useEffect, useRef, useState } from "react";
import { toApiError } from "../services/api";

/** Loads data on mount/dep change. `pollMs` may be a function of the latest data to stop polling when done. */
export function useFetch<T>(fn: () => Promise<T>, deps: DependencyList, pollMs?: number | ((d: T | null) => number | false)) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn); fnRef.current = fn;
  const seq = useRef(0);

  const load = useCallback(async (silent = false) => {
    const mine = ++seq.current;
    if (!silent) setLoading(true);
    try { const r = await fnRef.current(); if (mine === seq.current) { setData(r); setError(null); } }
    catch (e) { if (mine === seq.current) setError(toApiError(e).message); }
    finally { if (mine === seq.current) setLoading(false); }
  }, []);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void load(); }, deps);

  useEffect(() => {
    const ms = typeof pollMs === "function" ? pollMs(data) : pollMs;
    if (!ms) return;
    const t = setInterval(() => void load(true), ms);
    return () => clearInterval(t);
  }, [pollMs, data, load]);

  return { data, error, loading, reload: () => load(), setData };
}
