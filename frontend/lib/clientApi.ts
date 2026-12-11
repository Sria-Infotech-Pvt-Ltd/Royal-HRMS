"use client";
import axios from "axios";
import type { AxiosError, InternalAxiosRequestConfig } from "axios";
import { API_BASE } from "./config";
import { clearAuth } from "./auth";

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
export function resetSessionExpired() { _sessionKnownExpired = false; }

const clientApi = axios.create({
  baseURL: API_BASE,
  timeout: 15000,
  headers: { "Content-Type": "application/json" },
  withCredentials: true,
});

// ── Request: fix FormData Content-Type ────────────────────────────────────────
clientApi.interceptors.request.use((config) => {
  // When the body is FormData, remove the default Content-Type so the browser
  // can set multipart/form-data with the correct boundary automatically.
  if (config.data instanceof FormData) {
    delete config.headers["Content-Type"];
  }
  return config;
});

// ── Refresh mutex — one in-flight refresh, others queue ───────────────────────
let isRefreshing = false;
type QueueItem = { resolve: () => void; reject: (err: unknown) => void };
let refreshQueue: QueueItem[] = [];

function flushQueue(err: unknown, succeeded: boolean) {
  refreshQueue.forEach(({ resolve, reject }) =>
    succeeded ? resolve() : reject(err)
  );
  refreshQueue = [];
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

clientApi.interceptors.response.use(
  (res) => res,
  async (err: AxiosError) => {
    const original = err.config as RetryConfig | undefined;

    if (err.response?.status === 403 && isModuleNotEnabled(err)) resyncModules();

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
      await axios.post(
        `${API_BASE}/token/refresh/`,
        {},
        { withCredentials: true, headers: { "Content-Type": "application/json" } }
      );

      flushQueue(null, true);
      return clientApi(original);
    } catch (refreshErr) {
      flushQueue(refreshErr, false);
      dispatchSessionExpired();
      return Promise.reject(normaliseError(refreshErr));
    } finally {
      isRefreshing = false;
    }
  }
);

// ── Renew the access token on demand (e.g. right before a long upload) ────────
// Same refresh call, mutex and queue as the 401 handler above, so it never runs
// twice at once. The access token lives 15 min and is checked only when the
// server starts handling a request — after a large upload has fully arrived —
// so renewing first gives the upload the token's full lifetime. A refused
// refresh ends the session like the 401 handler does; a network failure doesn't.
export async function refreshSession(): Promise<void> {
  if (_sessionKnownExpired) throw new Error("Your session has expired. Please sign in again.");
  if (isRefreshing) {
    return new Promise<void>((resolve, reject) => { refreshQueue.push({ resolve, reject }); });
  }
  isRefreshing = true;
  try {
    await axios.post(
      `${API_BASE}/token/refresh/`,
      {},
      { withCredentials: true, headers: { "Content-Type": "application/json" } }
    );
    flushQueue(null, true);
  } catch (err) {
    flushQueue(err, false);
    if ((err as AxiosError).response) dispatchSessionExpired();
    throw normaliseError(err);
  } finally {
    isRefreshing = false;
  }
}

/** Request option: on 401, don't renew-and-resend (a large upload is never sent twice). */
export const NO_AUTH_RETRY = { _retry: true } as const;

// ── Module switched off (plan change) → refresh the session's module list ─────
// The API blocks a module the moment the company's plan drops it, but menus /
// widgets read the module list from the access token (renewed every 15 min).
// On the API's "… is not enabled for your company" answer, renew the token now
// and tell DashboardShell to re-render with it. At most once a minute.
const MODULE_OFF_TEXT = "is not enabled for your company";
let _lastModuleResync = 0;

function isModuleNotEnabled(err: AxiosError): boolean {
  const msg = (err.response?.data as { message?: unknown } | undefined)?.message;
  return typeof msg === "string" && msg.includes(MODULE_OFF_TEXT);
}

function resyncModules(): void {
  if (typeof window === "undefined" || Date.now() - _lastModuleResync < 60_000) return;
  _lastModuleResync = Date.now();
  axios.post(`${API_BASE}/token/refresh/`, {}, { withCredentials: true, headers: { "Content-Type": "application/json" } })
    .then(() => window.dispatchEvent(new Event(MODULES_CHANGED_EVENT)))
    .catch(() => { /* the normal 401 flow handles a dead session */ });
}

export const MODULES_CHANGED_EVENT = "session:modules-changed";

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
function normaliseError(err: unknown) {
  const e = err as AxiosError<{ message?: string; error?: string; data?: unknown }>;
  const message =
    e?.response?.data?.message ??
    e?.response?.data?.error ??
    (e as { message?: string })?.message ??
    "An unexpected error occurred.";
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
