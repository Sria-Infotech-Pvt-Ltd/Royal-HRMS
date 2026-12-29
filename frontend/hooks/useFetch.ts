import { useState, useEffect, useCallback, useRef } from "react";
import type { AxiosResponse } from "axios";
import clientApi from "@/lib/clientApi";
import { onMasterDataCreated } from "@/lib/masterDataEvents";

interface FetchState<T> {
  data:    T | null;
  loading: boolean;
  error:   string | null;
  // HTTP status of the last failed request, or null if it hasn't failed
  // (or succeeded). Lets consumers distinguish "genuinely empty" from
  // e.g. a 403 permission gate, which look identical if you only check
  // whether `data` is empty.
  status:  number | null;
  refetch: () => void;
  // Fetch again without the loading state: what is on screen stays until the new answer arrives, and a failure changes nothing.
  refetchQuietly: () => void;
}

export interface UseFetchOptions {
  // When true, a successful response for this exact URL is kept in a small
  // in-memory (module-level, per browser tab) cache and reused instead of
  // re-hitting the API the next time a useFetch(url, { cache: true }) call
  // mounts for the same URL — e.g. the Hire wizard's Employment step
  // re-fetching the same 7 lookup endpoints (roles/branches/positions/etc.)
  // every time that step is reopened within one wizard session (QA #67).
  // Off by default so every other existing useFetch() call keeps its
  // current always-refetch behavior unchanged.
  cache?:    boolean;
  // How long a cached entry stays fresh before a mount triggers a real
  // refetch again. Default 5 minutes — long enough to cover flipping
  // between wizard steps, short enough that stale lookup data (e.g. a
  // newly added Role) doesn't linger for an entire session.
  cacheTtlMs?: number;
  // Answer as the signed-in person even while an admin is viewing another employee's workspace — for the
  // page chrome (top bar photo), which must not switch to the viewed employee.
  asSignedInUser?: boolean;
  // Keep a list that other people change (their approval of my request) current while the page stays open: fetch again, quietly
  // (no loading state, the rows already on screen stay put, a failed fetch changes nothing), when the tab comes back into view,
  // the window is focused, or the app announces REQUESTS_UPDATED_EVENT (a notification just arrived). Off by default.
  refreshOnReturn?: boolean;
}

/** Fired on window when a notification arrives, so lists opted in with `refreshOnReturn` fetch again. */
export const REQUESTS_UPDATED_EVENT = "requests:updated";
// Tab-visible and window-focus fire together; one fetch is enough.
const RETURN_REFRESH_MIN_GAP_MS = 3000;

const DEFAULT_CACHE_TTL_MS = 5 * 60 * 1000;

// Module-level so it survives remounts of the component (reopening a wizard
// step) but not a full page reload — matches "within the same wizard
// session" from QA #67, not a permanent cross-session cache.
const responseCache = new Map<string, { data: unknown; expiresAt: number }>();

// A new master record (saved in this tab or another one) can belong to any kept list, so none of them is reused after it.
onMasterDataCreated(() => responseCache.clear());

// GETs currently on their way, by URL. Several components on one screen often ask for the same URL in the same moment (the
// Home page asked for attendance/today five times), and each of those was a separate round trip. A request that mounts while an
// identical one is still in flight now joins it. Nothing is kept once it finishes, so nothing can go stale, and an explicit
// refetch() (after a punch, a save...) always makes its own request so it can never receive an answer from before the change.
const inFlightGets = new Map<string, Promise<AxiosResponse<unknown>>>();

function getShared(url: string, asSignedInUser: boolean, joinInFlight: boolean): Promise<AxiosResponse<unknown>> {
  const key = `${asSignedInUser ? "self" : "view"}:${url}`;
  const running = joinInFlight ? inFlightGets.get(key) : undefined;
  if (running) return running;
  const request: Promise<AxiosResponse<unknown>> = clientApi
    .get<unknown>(url, asSignedInUser ? { headers: { "X-View-As-Employee": "" } } : undefined)
    .finally(() => { if (inFlightGets.get(key) === request) inFlightGets.delete(key); });
  inFlightGets.set(key, request);
  return request;
}

export function useFetch<T>(url: string | null, options?: UseFetchOptions): FetchState<T> {
  const useCache = options?.cache ?? false;
  const cacheTtlMs = options?.cacheTtlMs ?? DEFAULT_CACHE_TTL_MS;
  const asSignedInUser = options?.asSignedInUser ?? false;
  const refreshOnReturn = options?.refreshOnReturn ?? false;

  // Date.now() is impure, so this freshness check must run inside a
  // useState lazy initializer (evaluated once, at mount) rather than as a
  // plain expression in the render body.
  const [data,    setData]    = useState<T | null>(() => {
    const cached = useCache && url ? responseCache.get(url) : undefined;
    return cached && cached.expiresAt > Date.now() ? (cached.data as T) : null;
  });
  const [loading, setLoading] = useState<boolean>(() => {
    const cached = useCache && url ? responseCache.get(url) : undefined;
    const hasFreshCache = !!cached && cached.expiresAt > Date.now();
    return !!url && !hasFreshCache;
  });
  const [error,   setError]   = useState<string | null>(null);
  const [status,  setStatus]  = useState<number | null>(null);
  const counter = useRef(0);

  const run = useCallback((opts?: { bypassCache?: boolean; quiet?: boolean }) => {
    if (!url) { setData(null); setLoading(false); setError(null); setStatus(null); return; }

    if (useCache && !opts?.bypassCache) {
      const entry = responseCache.get(url);
      if (entry && entry.expiresAt > Date.now()) {
        setData(entry.data as T);
        setError(null);
        setStatus(null);
        setLoading(false);
        return;
      }
    }

    const ticket = ++counter.current;
    if (!opts?.quiet) {
      setLoading(true);
      setError(null);
      setStatus(null);
    }
    getShared(url, asSignedInUser, !opts?.bypassCache)
      .then(r => {
        if (ticket !== counter.current) return;
        // Unwrap the {success, message, data} envelope by checking for the
        // "data" key's presence, not its truthiness — a `?? fallback` here
        // would treat a legitimate `data: null` (e.g. "nothing configured
        // yet") as absent and fall back to the whole envelope object,
        // which is truthy and has none of T's real fields.
        const body = r.data as unknown;
        const hasEnvelope = body !== null && typeof body === "object" && "data" in body;
        const resolved = hasEnvelope ? (body as { data: T }).data : (body as T);
        setData(resolved);
        setError(null);
        setStatus(null);
        if (useCache) {
          responseCache.set(url, { data: resolved, expiresAt: Date.now() + cacheTtlMs });
        }
      })
      .catch((err: unknown) => {
        if (ticket !== counter.current || opts?.quiet) return;   // a quiet refresh that fails leaves what is on screen alone
        const msg =
          (err as { response?: { data?: { message?: string } } })
            ?.response?.data?.message ?? "Request failed.";
        setError(msg);
        setStatus((err as { status?: number })?.status ?? null);
      })
      .finally(() => {
        if (ticket === counter.current) setLoading(false);
      });
  }, [url, useCache, cacheTtlMs, asSignedInUser]);

  useEffect(() => { run(); }, [run]);

  // refetch() always bypasses the cache and hits the API — a consumer that
  // explicitly asks to refetch means "get me the latest", not "give me back
  // what I already have cached".
  const refetch = useCallback(() => run({ bypassCache: true }), [run]);
  const refetchQuietly = useCallback(() => run({ bypassCache: true, quiet: true }), [run]);

  useEffect(() => {
    if (!refreshOnReturn || !url) return;
    let lastAt = 0;
    function refreshQuietly() {
      if (document.visibilityState !== "visible" || Date.now() - lastAt < RETURN_REFRESH_MIN_GAP_MS) return;
      lastAt = Date.now();
      run({ bypassCache: true, quiet: true });
    }
    document.addEventListener("visibilitychange", refreshQuietly);
    window.addEventListener("focus", refreshQuietly);
    window.addEventListener(REQUESTS_UPDATED_EVENT, refreshQuietly);
    return () => {
      document.removeEventListener("visibilitychange", refreshQuietly);
      window.removeEventListener("focus", refreshQuietly);
      window.removeEventListener(REQUESTS_UPDATED_EVENT, refreshQuietly);
    };
  }, [refreshOnReturn, url, run]);

  return { data, loading, error, status, refetch, refetchQuietly };
}
