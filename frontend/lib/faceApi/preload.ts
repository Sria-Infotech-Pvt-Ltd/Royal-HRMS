// The ONE place that schedules the background download + warm-up of the face models. FaceModelPreloader (dashboard
// shell) uses it today; any screen that knows a face capture is about to happen (a punch button, a registration card)
// can call it too. Callers share one timer, so the same work is never scheduled twice, and the loader's shared
// promises already stop the files being downloaded twice.
//
// Only call it once you know the person will be asked for a face (Face ID mandatory for them): organisations with
// Face ID off must never pay the ~7 MB.
//
// Normal (`"background"`) priority works in two steps. As soon as the page's `load` event has fired and the browser
// is idle, the SMALL detector + landmark models (~0.56 MB) are loaded and warmed - they are what the camera screen
// needs before it can show anything, so a Punch In clicked right after the dashboard opens no longer waits for them.
// The LARGE recognition model (~6.4 MB, needed only at the final capture step) follows START_DELAY_MS later at an
// idle moment (capped at IDLE_CAP_MS): on a slow connection the dashboard's own requests get the bandwidth first.
// `"soon"` is for a screen where the face step is the next thing the person does: it skips the delay. A "soon" call
// while a "background" one is waiting upgrades the pending timer instead of adding a second one.
import { getModelLoadState, loadDetectionModels, loadFaceApiModels } from "./loadModels";
import { prepareExtraModels } from "./onnx/captureExtras";

export type PreloadPriority = "background" | "soon";

/** How long after the page has loaded a background preload may begin. */
export const START_DELAY_MS = 4000;
/** The longest a preload then waits for an idle moment. */
export const IDLE_CAP_MS = 3000;
/** Without requestIdleCallback, a "soon" preload starts after this short delay. */
const SOON_FALLBACK_MS = 300;

interface Scheduled {
  refs: number;
  priority: PreloadPriority;
  cancel: () => void;
}

let scheduled: Scheduled | null = null;
const noop = (): void => undefined;

function run(): void {
  scheduled = null;
  // Errors are swallowed: the capture flow retries the load itself, with a visible error and Try Again, when needed.
  void loadFaceApiModels().catch(() => undefined);
  // The optional extra models (onnx/captureExtras.ts; none unless configured) load beside them, in their own worker.
  void prepareExtraModels();
}

function runDetection(): void {
  // Errors are swallowed here too: the full preload, or the capture flow itself, tries again.
  void loadDetectionModels().catch(() => undefined);
}

function whenIdle(task: () => void = run): () => void {
  if (typeof window.requestIdleCallback === "function") {
    const id = window.requestIdleCallback(task, { timeout: IDLE_CAP_MS });
    return () => window.cancelIdleCallback(id);
  }
  const id = window.setTimeout(task, SOON_FALLBACK_MS);
  return () => window.clearTimeout(id);
}

function scheduleBackground(): () => void {
  let cancelInner: () => void = noop;
  let cancelDetection: () => void = noop;
  let delayTimer: number | undefined;
  const afterLoad = () => {
    cancelDetection = whenIdle(runDetection);
    delayTimer = window.setTimeout(() => { cancelInner = whenIdle(); }, START_DELAY_MS);
  };
  if (document.readyState === "complete") afterLoad();
  else window.addEventListener("load", afterLoad, { once: true });
  return () => {
    window.removeEventListener("load", afterLoad);
    if (delayTimer !== undefined) window.clearTimeout(delayTimer);
    cancelDetection();
    cancelInner();
  };
}

/**
 * Schedules the preload (once). Returns a cancel function for an effect cleanup; the shared timer is cancelled only
 * when every caller has cancelled. A no-op when the models are already loading or ready, or outside a browser.
 */
export function scheduleFaceModelPreload(priority: PreloadPriority = "background"): () => void {
  if (typeof window === "undefined") return noop;
  const state = getModelLoadState();
  // "loading" with a preload still pending = only the small models are in (the background step above): a "soon" call
  // must still be able to bring the large one forward.
  if (state === "ready" || (state === "loading" && !scheduled)) return noop;

  if (!scheduled) {
    scheduled = { refs: 0, priority, cancel: priority === "soon" ? whenIdle() : scheduleBackground() };
  } else if (priority === "soon" && scheduled.priority === "background") {
    scheduled.cancel();
    scheduled.cancel = whenIdle();
    scheduled.priority = "soon";
  }

  const entry = scheduled;
  entry.refs += 1;
  let cancelled = false;
  return () => {
    if (cancelled) return;
    cancelled = true;
    entry.refs -= 1;
    if (entry.refs <= 0 && scheduled === entry) {
      entry.cancel();
      scheduled = null;
    }
  };
}

/** Test-only. */
export function __resetPreloadForTests(): void {
  scheduled?.cancel();
  scheduled = null;
}
