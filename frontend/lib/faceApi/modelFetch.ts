// Fetches the face-model weight files from /models so their bytes can be counted for the progress bar and left in the
// browser HTTP cache (see the /models cache headers in next.config.ts); face-api.js's loadFromUri() then reads them
// from that cache instead of downloading everything a second time.
//
// With the loader reliability layer on (isFaceLoaderV2, default on):
//   * a file that makes NO progress for MODEL_STALL_TIMEOUT_MS is aborted - the timer restarts on every chunk, so a
//     slow-but-moving download on a weak connection is never killed;
//   * a timeout, a network error or a 5xx is retried ONCE; a 4xx (e.g. a missing file, or a proxy rule answering with
//     an HTML page) is deterministic and fails at once;
//   * "Downloading" is reported only once a request has really been pending for a moment (a cached read is instant);
//   * whether each big shard came from the browser cache is recorded (telemetry models_cache).
import { isFaceLoaderV2 } from "./flowConfig";
import { ModelLoadError, recordModelCache, setModelLoadInfo } from "./modelLoadState";

export const MODEL_URL = "/models";
/** A model file that makes no progress for this long is aborted (then retried once). */
export const MODEL_STALL_TIMEOUT_MS = 30_000;
/** A fetch still pending after this long is real network work, so the UI may say "Downloading". */
const DOWNLOADING_AFTER_MS = 250;

async function readBody(res: Response, onBytes: (n: number) => void, onChunk: () => void): Promise<void> {
  if (!res.body) {
    onBytes(0);
    await res.arrayBuffer();
    return;
  }
  const reader = res.body.getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    onChunk();
    onBytes(value.byteLength);
  }
}

/** The previous behaviour (loader layer off): stream one file for byte progress, no timeout, no retry. */
async function legacyPrefetchFile(name: string, onBytes: (n: number) => void): Promise<void> {
  const res = await fetch(`${MODEL_URL}/${name}`, { cache: "force-cache" });
  if (!res.ok) throw new Error(`Failed to fetch model file ${name}: ${res.status}`);
  await readBody(res, onBytes, () => undefined);
}

/**
 * Whether a weight file was served from the browser cache, from its Resource Timing entry: a cached read transfers
 * (almost) no bytes while its decoded body is the full size. Judged only on the big shard files (a tiny JSON manifest
 * is too small for the ratio to mean anything); undefined whenever the entry is missing or has no sizes.
 */
export function wasServedFromCache(name: string): boolean | undefined {
  if (!name.includes("shard")) return undefined;
  try {
    const url = new URL(`${MODEL_URL}/${name}`, window.location.href).href;
    const entries = performance.getEntriesByName(url, "resource") as PerformanceResourceTiming[]; // resource entries are always PerformanceResourceTiming
    const entry = entries[entries.length - 1];
    if (!entry || !(entry.decodedBodySize > 0)) return undefined;
    return entry.transferSize < entry.decodedBodySize * 0.05;
  } catch {
    return undefined;
  }
}

function toLoadError(err: unknown, aborted: boolean, name: string): ModelLoadError {
  if (err instanceof ModelLoadError) return err;
  if (aborted) return new ModelLoadError("timeout", `Model file ${name} made no progress for ${MODEL_STALL_TIMEOUT_MS / 1000}s`);
  const detail = err instanceof Error ? err.message : "request failed";
  return new ModelLoadError("network", `Failed to fetch model file ${name}: ${detail}`);
}

function isRetriable(err: ModelLoadError): boolean {
  if (err.reason === "timeout" || err.reason === "network") return true;
  return err.reason === "http" && (err.status ?? 0) >= 500;
}

async function fetchOnce(name: string, onBytes: (n: number) => void, reportDownloading: boolean): Promise<void> {
  const controller = new AbortController();
  let stallTimer: ReturnType<typeof setTimeout> | undefined;
  const armStallTimer = () => {
    clearTimeout(stallTimer);
    stallTimer = setTimeout(() => controller.abort(), MODEL_STALL_TIMEOUT_MS);
  };
  const downloadingTimer = reportDownloading
    ? setTimeout(() => setModelLoadInfo({ phase: "downloading" }), DOWNLOADING_AFTER_MS)
    : undefined;
  try {
    armStallTimer();
    const res = await fetch(`${MODEL_URL}/${name}`, { cache: "force-cache", signal: controller.signal });
    if (!res.ok) throw new ModelLoadError("http", `Failed to fetch model file ${name}: ${res.status}`, res.status);
    await readBody(res, onBytes, armStallTimer);
    recordModelCache(wasServedFromCache(name));
  } catch (err: unknown) {
    throw toLoadError(err, controller.signal.aborted, name);
  } finally {
    clearTimeout(stallTimer);
    clearTimeout(downloadingTimer);
  }
}

/** Fetches one file (see the module comment). `reportDownloading` is true for the camera-gating detector files. */
export async function prefetchModelFile(name: string, onBytes: (n: number) => void, reportDownloading: boolean): Promise<void> {
  if (!isFaceLoaderV2()) return legacyPrefetchFile(name, onBytes);
  try {
    await fetchOnce(name, onBytes, reportDownloading);
  } catch (err: unknown) {
    const failure = toLoadError(err, false, name);
    if (!isRetriable(failure)) throw failure;
    await fetchOnce(name, onBytes, reportDownloading);
  }
}

export async function prefetchModelFiles(
  files: Record<string, number>, onBytes: (n: number) => void, reportDownloading: boolean,
): Promise<void> {
  await Promise.all(Object.keys(files).map(name => prefetchModelFile(name, onBytes, reportDownloading)));
}
