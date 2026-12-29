"use client";
import axios from "axios";
import type { AxiosError, InternalAxiosRequestConfig } from "axios";
import { API_BASE } from "./config";
import { clearAuth } from "./auth";
import { watchMasterDataWrites } from "./masterDataWrites";
import { viewAsHeaderFor } from "./viewAs";

// Endpoints that must never trigger a silent refresh on 401
const AUTH_URLS = [
  "/login/",
  "/token/refresh/",
  "/forgot-password/",
  "/verify-otp/",
  "/reset-password/",
];

// Set to true during intentional logout so in-flight 401s don't show the
// session-expired overlay after the user has already chosen to sign out.
let _intentionalLogout = false;
export function markIntentionalLogout() { _intentionalLogout = true; }

// Set to true once a refresh attempt has actually failed. Without this,
// every widget still mounted during the few seconds between "session expired"
// and the redirect to /login (dashboard pages fire many concurrent requests)
// independently retries the refresh call and 401s again, hammering
// /token/refresh/ in a burst. Reset on the next successful login.
let _sessionKnownExpired = false;
// A sign-in also ends any earlier intentional sign-out: that flag lives in module state, which survives a soft navigation
// from "log out" to "log in", and left set it silently disabled the keep-alive and the session-expired event for the new session.
export function resetSessionExpired() { _sessionKnownExpired = false; _intentionalLogout = false; }

/** True once a refresh attempt has failed: the session is over, so background work (polling) should stop. */
export function isSessionKnownExpired(): boolean { return _sessionKnownExpired; }

/** Calls `listener` when the session expires (the same event that shows the session-expired overlay). Returns an unsubscribe. */
export function onSessionExpired(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener("session:expired", listener);
  return () => window.removeEventListener("session:expired", listener);
}

const DEFAULT_TIMEOUT_MS = 15000;
// A request that carries a file. How long it takes is set by the person's upload speed, not by the server: measured on a
// 0.3-0.5 Mbit/s connection, a 1.2 MB document needs ~20 s to reach the file store, 40+ s with two uploading at once. At
// the 15 s default the browser gave up, showed "could not reach the server", and the upload then finished and was saved on
// the server anyway. The server's own limits (5 MB per file, its storage client's timeouts) still apply.
const UPLOAD_TIMEOUT_MS = 120000;

const clientApi = axios.create({
  baseURL: API_BASE,
  timeout: DEFAULT_TIMEOUT_MS,
  headers: { "Content-Type": "application/json" },
  withCredentials: true,
});

// ── Request: fix FormData Content-Type ────────────────────────────────────────
clientApi.interceptors.request.use((config) => {
  // When the body is FormData, remove the default Content-Type so the browser
  // can set multipart/form-data with the correct boundary automatically.
  if (config.data instanceof FormData) {
    delete config.headers["Content-Type"];
    // Longer timeout for a file upload, unless the caller chose its own (a different value from the instance default).
    if (config.timeout === DEFAULT_TIMEOUT_MS) config.timeout = UPLOAD_TIMEOUT_MS;
  }
  // While an admin views an employee's workspace, ask the server to answer as that employee (read-only). A request
  // that already sets the header (even empty, to stay as the signed-in person) is left alone.
  const viewAs = viewAsHeaderFor(config.url);
  if (viewAs && config.headers[viewAs.name] === undefined) config.headers[viewAs.name] = viewAs.value;
  return config;
});

// ── Refresh mutex — one in-flight refresh per tab, others queue ────────────────
let isRefreshing = false;
type QueueItem = { resolve: () => void; reject: (err: unknown) => void };
let refreshQueue: QueueItem[] = [];

function flushQueue(err: unknown, succeeded: boolean) {
  refreshQueue.forEach(({ resolve, reject }) =>
    succeeded ? resolve() : reject(err)
  );
  refreshQueue = [];
}

// ── Cross-tab refresh coordination ─────────────────────────────────────────────
// The mutex above only serializes refreshes within one tab's JS context. The
// backend rotates the refresh token cookie on every use and blacklists the old
// one (SIMPLE_JWT ROTATE_REFRESH_TOKENS/BLACKLIST_AFTER_ROTATION, settings.py)
// — with two tabs/windows of the dashboard open, both can have their access
// token expire around the same moment, both call /token/refresh/, and whichever
// request the server processes second is carrying a refresh token the first
// request already rotated out, so it gets rejected with 401 even though the
// session is genuinely still valid. That looked like a real bug report (a
// refresh token failing well before its real 7-day lifetime) and traces back
// to exactly this race, not an actual expired/invalid session.
//
// navigator.locks serializes the critical section across every tab of this
// origin, not just this module instance, so only one tab ever calls
// /token/refresh/ at a time. A tab that was waiting on the lock then checks
// whether another tab already refreshed in roughly the last few seconds —
// if so its own cookie is already fresh (cookies are shared browser-wide), so
// it skips calling refresh again and just retries the original request.
const REFRESH_LOCK_NAME = "royal-hrms-token-refresh";
const LAST_REFRESH_KEY = "royal_hrms_last_token_refresh_at";
const RECENT_REFRESH_WINDOW_MS = 4000;

// This tab's own record of its last refresh, for when localStorage is blocked (private mode): the cross-tab record is then
// unavailable, but the keep-alive below must still know roughly how old the login is.
let lastRefreshInThisTab = 0;

function lastRefreshAt(): number {
  try {
    return Number(localStorage.getItem(LAST_REFRESH_KEY) ?? "0");   // shared by every tab; 0 when nothing is recorded yet
  } catch {
    return lastRefreshInThisTab;                                      // storage blocked: this tab's own record
  }
}

function recentlyRefreshedElsewhere(): boolean {
  try {
    const last = Number(localStorage.getItem(LAST_REFRESH_KEY) ?? "0");
    return Date.now() - last < RECENT_REFRESH_WINDOW_MS;
  } catch {
    return false; // localStorage unavailable (private mode, etc.) — never skip on its account
  }
}

function markRefreshedNow(): void {
  lastRefreshInThisTab = Date.now();
  try { localStorage.setItem(LAST_REFRESH_KEY, String(lastRefreshInThisTab)); } catch { /* best-effort */ }
}

// The refresh call is made with plain axios (not clientApi, whose interceptor would try to refresh the refresh), so it needs
// its own timeout: without one a hung refresh would hold the cross-tab lock, and every request queued behind it, forever.
const REFRESH_TIMEOUT_MS = 15000;

async function callTokenRefresh(): Promise<void> {
  if (recentlyRefreshedElsewhere()) return;
  await axios.post(
    `${API_BASE}/token/refresh/`,
    {},
    { withCredentials: true, headers: { "Content-Type": "application/json" }, timeout: REFRESH_TIMEOUT_MS }
  );
  markRefreshedNow();
}

// One refresh at a time within this tab, whoever asks (the 401 interceptor, the notification socket, the onboarding page).
// navigator.locks already serializes tabs, but it is not available everywhere, and callers that queue behind the lock would
// otherwise each go on to make their own call.
let inFlightRefresh: Promise<void> | null = null;

export function refreshAccessToken(): Promise<void> {
  if (inFlightRefresh) return inFlightRefresh;
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  const attempt = locks ? locks.request<void>(REFRESH_LOCK_NAME, () => callTokenRefresh()) : callTokenRefresh();
  inFlightRefresh = attempt.finally(() => { inFlightRefresh = null; });
  return inFlightRefresh;
}

/**
 * Refresh the access cookie for a background caller (the notification socket, the keep-alive): same lock, same recent-refresh
 * check, same single in-flight call as every other refresh, and it never throws. A refresh the server rejects (401) ends the
 * session exactly as the interceptor below does; any other failure (503, timeout, offline) leaves the session alone.
 */
export function refreshAccessTokenQuietly(): Promise<void> {
  if (_sessionKnownExpired) return Promise.resolve();   // already over: no further calls to /token/refresh/
  return refreshAccessToken().catch((refreshErr: unknown) => {
    // A refresh token the server rejected means the session is over, whoever noticed first. Ending it here (once) sends every
    // tab to /login instead of leaving mounted widgets to 401 one after another.
    if (isRefreshTokenRejected(refreshErr) && !_sessionKnownExpired) dispatchSessionExpired();
  });
}

// The access login lasts 15 minutes. Renewing it once it is 11 minutes old leaves a few minutes to spare, so a request is
// rarely the one to find it expired.
const RENEW_LOGIN_AFTER_MS = 11 * 60 * 1000;

/** True when the access login is old enough that it should be renewed now (or when no refresh has been recorded yet). */
export function loginNeedsRenewal(now: number = Date.now()): boolean {
  return now - lastRefreshAt() > RENEW_LOGIN_AFTER_MS;
}

/**
 * Renew the login ahead of its expiry, for the keep-alive hook: same lock, same single in-flight call and same recent-refresh
 * check as every other refresh, and it never throws. It does nothing once the session is known to be over or after a sign-out
 * chosen by the person, and nothing while the login is still young.
 */
export function renewLoginIfStale(): Promise<void> {
  if (_sessionKnownExpired || _intentionalLogout || !loginNeedsRenewal()) return Promise.resolve();
  return refreshAccessTokenQuietly();
}

/**
 * True only when the server said the refresh token itself is no good: 401, which is what /token/refresh/ answers for an
 * invalid, expired, already-rotated or missing token. Anything else says nothing about the token and must not end the
 * session: a 503 ("database temporarily unavailable"), another 5xx, a timeout or dropped connection (no response at all), or
 * a 403.
 */
export function isRefreshTokenRejected(err: unknown): boolean {
  return axios.isAxiosError(err) && err.response?.status === 401;
}

function dispatchSessionExpired() {
  isRefreshing = false;
  refreshQueue = [];
  _sessionKnownExpired = true;
  clearAuth();
  if (typeof window !== "undefined" && !_intentionalLogout) {
    window.dispatchEvent(new CustomEvent("session:expired"));
  }
}

// ── Response: silent refresh on 401, session-expired on refresh failure ────────
type RetryConfig = InternalAxiosRequestConfig & { _retry?: boolean };

// Announces every new master record (a Company Code, a position ...) to the forms waiting for it. Registered first on purpose.
watchMasterDataWrites(clientApi);

clientApi.interceptors.response.use(
  (res) => res,
  async (err: AxiosError) => {
    const original = err.config as RetryConfig | undefined;

    // Pass through: non-401, already-retried, or auth endpoints
    if (
      err.response?.status !== 401 ||
      !original ||
      original._retry ||
      AUTH_URLS.some(u => original.url?.endsWith(u))
    ) {
      return Promise.reject(normaliseError(await resolveBlobErrorData(err)));
    }

    // The session is already known dead (a prior refresh attempt failed) —
    // don't spend another round-trip on /token/refresh/ for every request
    // still in flight while the app finishes redirecting to /login.
    if (_sessionKnownExpired) {
      return Promise.reject(normaliseError(await resolveBlobErrorData(err)));
    }

    // Queue behind an in-flight refresh
    if (isRefreshing) {
      original._retry = true;
      return new Promise((resolve, reject) => {
        refreshQueue.push({
          resolve: () => resolve(clientApi(original)),
          reject,
        });
      });
    }

    original._retry = true;
    isRefreshing = true;

    try {
      // The httpOnly refresh token cookie is sent automatically via withCredentials.
      await refreshAccessToken();

      flushQueue(null, true);
      return clientApi(original);
    } catch (refreshErr) {
      flushQueue(refreshErr, false);
      // Only a refresh token the server rejected ends the session. A transient failure (a 503 while the database blips, a
      // timeout, a dropped connection) fails just this request and leaves the session intact: the person stays signed in
      // and the next request tries the refresh again.
      if (isRefreshTokenRejected(refreshErr)) dispatchSessionExpired();
      return Promise.reject(normaliseError(refreshErr));
    } finally {
      isRefreshing = false;
    }
  }
);

// ── Unwrap blob error bodies ───────────────────────────────────────────────────
// Requests made with responseType: "blob" (file downloads) still get their
// error body delivered as a Blob even when the backend returned JSON (e.g. a
// 403 on a sample-file endpoint) — normaliseError below can't read `.message`
// off a Blob, so every blob-download call site silently fell back to axios's
// generic "Request failed with status code 403" instead of the real reason.
// Root-cause fix here rather than at each blob-download call site, matching
// how normaliseError itself was already fixed once for the same reason.
async function resolveBlobErrorData(err: AxiosError): Promise<AxiosError> {
  const data = err.response?.data;
  if (!(data instanceof Blob)) return err;
  try {
    const text = await data.text();
    const parsed = JSON.parse(text);
    return { ...err, response: { ...err.response, data: parsed } } as AxiosError;
  } catch {
    return err;
  }
}

// ── Normalise error shape for all callers ─────────────────────────────────────
export function normaliseError(err: unknown) {
  const e = err as AxiosError<{ message?: string; error?: string; data?: unknown }>;
  const message =
    e?.response?.data?.message ??
    e?.response?.data?.error ??
    // No `response` at all (not merely one without a `message` field) means
    // the request never got a reply from the server — a dropped connection,
    // a timeout, offline, CORS, etc. Axios's own `.message` for that case is
    // a raw, unfriendly string like "Network Error" or "timeout of 10000ms
    // exceeded" — never something to show a user as if the backend said it.
    (e?.response ? (e as { message?: string })?.message : undefined) ??
    (e?.response ? "An unexpected error occurred." : "Could not reach the server. Check your connection and try again.");
  const status = e?.response?.status ?? 500;
  // Preserve field-level validation errors (e.g. 422 responses with data.{field: [msg]})
  const data = e?.response?.data?.data;
  // Keep `response.data.message` too — every existing catch block across the app
  // reads that shape (the raw axios shape). Without it, this normalised object
  // has no `.response`, so those reads silently return undefined and fall back
  // to a generic message no matter what the backend actually said.
  return { message, status, data, response: { data: { message, data } } };
}

export default clientApi;
