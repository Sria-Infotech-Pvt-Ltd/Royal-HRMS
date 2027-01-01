// Remembers, per browser, that the face models' shaders have been compiled here before. The browser then has them in its
// own shader cache and the plain warm-up is fast, so the parallel precompile (shaderPrecompile.ts) would only add time.
//
// The marker is a guess - the browser can drop its cache at any time - so it is tied to the browser version, expires, and
// is cleared as soon as a warm-up turns out slow (which means the cache was cold after all).
const KEY = "aira_face_shaders_compiled";
const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
/** A detector + landmark warm-up slower than this compiled from scratch: ~2 s with a warm cache, 10 s and more without. */
export const COLD_WARMUP_MS = 4000;

export function areShadersLikelyCached(now: number = Date.now()): boolean {
  try {
    const stored = JSON.parse(window.localStorage.getItem(KEY) ?? "null") as { browser?: unknown; at?: unknown } | null;
    return stored?.browser === navigator.userAgent && typeof stored.at === "number" && now - stored.at < MAX_AGE_MS;
  } catch {
    return false; // storage blocked or unreadable: precompile
  }
}

export function markShadersCached(now: number = Date.now()): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ browser: navigator.userAgent, at: now }));
  } catch { /* storage blocked: the next visit precompiles again */ }
}

export function clearShaderMarker(): void {
  try { window.localStorage.removeItem(KEY); } catch { /* storage blocked */ }
}
