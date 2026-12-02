// Observable state of the face-model loader (see loadModels.ts), kept separate so the UI, telemetry and the preload
// scheduler can read it without importing the loader's fetching code. Pure module state, no DOM.
//
//   state:  idle -> loading -> ready | failed   (failed -> loading again on a retry)
//   phase:  what the camera-gating (detector) stage is doing - pulling bytes, or initialising / warming up
//   cache:  whether the big weight files came from the browser cache (from Resource Timing; "unknown" if it can't tell)

export type ModelLoadState = "idle" | "loading" | "ready" | "failed";
export type ModelLoadPhase = "downloading" | "preparing";
export type ModelFailureReason = "timeout" | "network" | "http" | "self_test" | "init";
export type ModelCacheStatus = "hit" | "miss" | "partial" | "unknown";

export interface ModelLoadInfo {
  state: ModelLoadState;
  phase: ModelLoadPhase;
  failureReason: ModelFailureReason | null;
  cache: ModelCacheStatus;
}

/** Thrown by the loader with a machine-readable reason; never carries image or descriptor data. */
export class ModelLoadError extends Error {
  reason: ModelFailureReason;
  status?: number;
  constructor(reason: ModelFailureReason, message: string, status?: number) {
    super(message);
    this.name = "ModelLoadError";
    this.reason = reason;
    this.status = status;
  }
}

const INITIAL: ModelLoadInfo = { state: "idle", phase: "preparing", failureReason: null, cache: "unknown" };

let info: ModelLoadInfo = INITIAL;
const listeners = new Set<() => void>();
const cacheTally = { hit: 0, miss: 0 };

export function setModelLoadInfo(patch: Partial<ModelLoadInfo>): void {
  const next = { ...info, ...patch };
  if (
    next.state === info.state && next.phase === info.phase &&
    next.failureReason === info.failureReason && next.cache === info.cache
  ) return;
  info = next; // a new object only when something changed, so useSyncExternalStore snapshots stay stable
  listeners.forEach(fn => fn());
}

/** Snapshot of the loader state (the same object until something changes). */
export function getModelLoadInfo(): ModelLoadInfo {
  return info;
}

export function getModelLoadState(): ModelLoadState {
  return info.state;
}

/** Subscribe to state changes; returns an unsubscribe function. */
export function subscribeModelLoadState(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

/** Starts a load attempt unless one is already running or done (a retry after "failed" starts a fresh one). */
export function beginModelLoadAttempt(): void {
  if (info.state === "loading" || info.state === "ready") return;
  cacheTally.hit = 0;
  cacheTally.miss = 0;
  setModelLoadInfo({ state: "loading", phase: "preparing", failureReason: null, cache: "unknown" });
}

export function markModelLoadFailed(err: unknown): void {
  const reason: ModelFailureReason = err instanceof ModelLoadError ? err.reason : "init";
  setModelLoadInfo({ state: "failed", phase: "preparing", failureReason: reason });
}

export function markModelLoadReady(): void {
  setModelLoadInfo({ state: "ready", phase: "preparing", failureReason: null });
}

/** Records one big file as served from the browser cache (true), the network (false) or unknown (undefined). */
export function recordModelCache(servedFromCache: boolean | undefined): void {
  if (servedFromCache === undefined) return;
  if (servedFromCache) cacheTally.hit += 1; else cacheTally.miss += 1;
  const { hit, miss } = cacheTally;
  setModelLoadInfo({ cache: miss === 0 ? "hit" : hit === 0 ? "miss" : "partial" });
}

/** Test-only: back to a cold, idle loader. */
export function __resetModelLoadStateForTests(): void {
  info = INITIAL;
  cacheTally.hit = 0;
  cacheTally.miss = 0;
}
