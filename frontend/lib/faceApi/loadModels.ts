// Loads the three face-api.js models the face flows need, from the self-hosted weights in public/models/ (see
// public/models/README.md for provenance - pinned to a specific face-api.js commit, not a CDN).
//
//   tinyFaceDetector   - locates the face in each video frame (fast enough to run every frame for the live preview).
//   faceLandmark68Net  - the 68-point landmark map used for the liveness check (eye/nose movement across frames).
//   faceRecognitionNet - generates the 128-d descriptor that becomes face_embedding. Its identity is exactly what the
//                        backend's FACE_RECOGNITION_MODEL_VERSION ('face-api.js-faceRecognitionNet-v1') pins the stored
//                        vector space to - never swap this model without also changing that backend constant (and
//                        re-registering every employee).
//
// The models are the SAME files for every user (one set per browser, cached on the device); an employee's own data is
// only the stored descriptor on the server.
//
// Two stages because of size: the detector + landmarks (~0.55 MB) are all the live preview and liveness challenge
// need, so the camera can start as soon as they are in; the recognition net (~6.5 MB, nearly all of the download) is
// only needed for the final descriptor, so it keeps downloading while the person is turning their head.
//
// Fetching, timeouts and retries live in modelFetch.ts; the observable state in modelLoadState.ts. With the loader
// reliability layer on (flowConfig.isFaceLoaderV2) the recognition download also starts as soon as the small detector
// FILES are in - in parallel with the detector's load + warm-up - and the recognition net must pass a self-test.
import * as faceapi from "face-api.js";
import { isValidDescriptor } from "./descriptor";
import { isFaceLoaderV2 } from "./flowConfig";
import { MODEL_URL, prefetchModelFiles } from "./modelFetch";
import { COLD_WARMUP_MS, areShadersLikelyCached, clearShaderMarker, markShadersCached } from "./shaderCacheMarker";
import { DETECTOR_JOB, LANDMARKS_JOB, RECOGNITION_JOB, precompileShaders, type PrecompileJob } from "./shaderPrecompile";
import {
  ModelLoadError, beginModelLoadAttempt, markModelLoadFailed, markModelLoadReady, setModelLoadInfo,
  __resetModelLoadStateForTests,
} from "./modelLoadState";

export {
  getModelLoadInfo, getModelLoadState, subscribeModelLoadState, ModelLoadError,
  type ModelLoadInfo, type ModelLoadPhase, type ModelLoadState,
} from "./modelLoadState";

// Approximate byte sizes of the files in public/models/ - only used to turn "bytes received so far" into a 0-1
// progress fraction for the loading UI, so being a little off is harmless. Keep the filenames in sync with that folder.
const DETECTION_FILES: Record<string, number> = {
  "tiny_face_detector_model-weights_manifest.json": 3_000,
  "tiny_face_detector_model-shard1": 193_321,
  "face_landmark_68_model-weights_manifest.json": 8_000,
  "face_landmark_68_model-shard1": 356_840,
};
const RECOGNITION_FILES: Record<string, number> = {
  "face_recognition_model-weights_manifest.json": 18_500,
  "face_recognition_model-shard1": 4_194_304,
  "face_recognition_model-shard2": 2_249_728,
};

let detectionPromise: Promise<void> | null = null;
let detectionDownload: Promise<void> | null = null; // stage 1's network part only
let recognitionPromise: Promise<void> | null = null;
let detectionReady = false;
let recognitionReady = false;
let progress = 0; // 0-1, progress of the DETECTION stage - the one the camera waits for
const progressListeners = new Set<(p: number) => void>();

function setProgress(p: number): void {
  progress = Math.max(progress, Math.min(1, p)); // never goes backwards
  progressListeners.forEach(fn => fn(progress));
}

/** Progress of the models needed to START the camera flow, 0-1 (1 once they are loaded and warm). */
export function getModelLoadProgress(): number {
  return progress;
}

/** Subscribe to progress updates; returns an unsubscribe function. */
export function subscribeModelLoadProgress(fn: (p: number) => void): () => void {
  progressListeners.add(fn);
  return () => { progressListeners.delete(fn); };
}

/** True once the detector + landmark models are loaded (enough for framing and liveness). */
export function isDetectionReady(): boolean {
  return detectionReady;
}

/** True once the recognition model is loaded (and, with the loader layer on, passed its self-test). */
export function isRecognitionReady(): boolean {
  return recognitionReady;
}

function refreshReadyState(): void {
  if (detectionReady && recognitionReady) markModelLoadReady();
}

function makeWarmupCanvas(size: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    // Not a flat colour: a gradient avoids degenerate-input shortcuts in the first pass.
    const gradient = ctx.createLinearGradient(0, 0, size, size);
    gradient.addColorStop(0, "#808080");
    gradient.addColorStop(1, "#c0c0c0");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, size, size);
  }
  return canvas;
}

/** First visit with an empty shader cache: compile this stage's shaders in parallel before its warm-up needs them. */
async function precompileIfCold(jobs: PrecompileJob[]): Promise<void> {
  if (isFaceLoaderV2() && !areShadersLikelyCached()) await precompileShaders(jobs, makeWarmupCanvas);
}

/**
 * Runs each detection network once on a tiny dummy input. The first inference after load compiles the WebGL shaders
 * (typically 1-3 seconds), which would otherwise be spent while the employee is already in front of the camera.
 * Never throws - a failed warm-up only means that cost is paid on first real use.
 */
async function warmUpDetection(): Promise<void> {
  const startedAt = performance.now();
  try {
    await faceapi.tinyFaceDetector(makeWarmupCanvas(224), new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.5 }));
    await faceapi.nets.faceLandmark68Net.detectLandmarks(makeWarmupCanvas(112));
    // Slow although the marker said "cached": the browser dropped its cache, so do precompile the recognition model.
    if (performance.now() - startedAt > COLD_WARMUP_MS) clearShaderMarker();
  } catch {
    // Warm-up is an optimisation only.
  }
}

/**
 * The same one inference as a warm-up (so the shader-compile cost is still paid up front), but with the loader layer
 * on its output is CHECKED: exactly 128 finite values. A model that loaded but cannot produce a valid descriptor must
 * not start a capture - every vector it produced would be refused by the server as a mismatch and count towards the
 * employee's lockout. With the layer off this is the old, unchecked warm-up. Only the vector's length is reported.
 */
async function warmUpRecognition(): Promise<void> {
  const checked = isFaceLoaderV2();
  let output: ArrayLike<number>;
  try {
    output = await faceapi.nets.faceRecognitionNet.computeFaceDescriptor(makeWarmupCanvas(150)) as ArrayLike<number>; // one input -> one Float32Array
  } catch (err: unknown) {
    if (!checked) return; // warm-up only
    const detail = err instanceof Error ? err.message : "inference failed";
    throw new ModelLoadError("self_test", `Recognition self-test could not run: ${detail}`);
  }
  if (checked && !isValidDescriptor(output)) {
    const length = output && typeof output.length === "number" ? output.length : "unknown";
    throw new ModelLoadError("self_test", `Recognition self-test produced an invalid descriptor (length ${length})`);
  }
}

/**
 * Stage 1: detector + landmarks (small). Idempotent - safe to call from every mount; the network fetch happens once
 * per success. On failure the cached promise is cleared so the next call (e.g. "Try Again") really re-issues the
 * request instead of replaying the same rejection for the rest of the tab's life.
 */
export function loadDetectionModels(): Promise<void> {
  if (!detectionPromise) {
    beginModelLoadAttempt();
    let received = 0;
    const total = Object.values(DETECTION_FILES).reduce((a, b) => a + b, 0);
    const download = prefetchModelFiles(DETECTION_FILES, n => { received += n; setProgress((received / total) * 0.9); }, true)
      .then(() => { setModelLoadInfo({ phase: "preparing" }); });
    detectionDownload = download;
    detectionPromise = download
      .then(() => Promise.all([
        faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL),
        faceapi.nets.faceLandmark68Net.loadFromUri(MODEL_URL),
      ]))
      .then(() => precompileIfCold([DETECTOR_JOB, LANDMARKS_JOB]))
      .then(() => warmUpDetection())
      .then(() => { detectionReady = true; setProgress(1); refreshReadyState(); })
      .catch((err: unknown) => {
        detectionPromise = null;
        detectionDownload = null;
        progress = 0;
        markModelLoadFailed(err);
        throw err;
      });
  }
  return detectionPromise;
}

/**
 * Stage 2: the recognition net (large). Idempotent, with the same retry-after-failure behaviour as stage 1.
 * Loader layer off: starts only after stage 1 has completely finished. On: the download starts as soon as stage 1's
 * own files are in, in parallel with stage 1's load + warm-up; the recognition net's load and self-test still wait for
 * stage 1, so the two never run inference at the same time.
 */
export function loadRecognitionModel(): Promise<void> {
  if (!recognitionPromise) {
    beginModelLoadAttempt();
    const detection = loadDetectionModels();
    const recognitionDownload = isFaceLoaderV2()
      ? (detectionDownload ?? Promise.resolve()).then(() => prefetchModelFiles(RECOGNITION_FILES, () => undefined, false))
      : detection.then(() => prefetchModelFiles(RECOGNITION_FILES, () => undefined, false));
    recognitionPromise = Promise.all([detection, recognitionDownload])
      .then(() => faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL))
      .then(() => precompileIfCold([RECOGNITION_JOB]))
      .then(() => warmUpRecognition())
      .then(() => { recognitionReady = true; markShadersCached(); refreshReadyState(); })
      .catch((err: unknown) => {
        recognitionPromise = null;
        markModelLoadFailed(err);
        throw err;
      });
  }
  return recognitionPromise;
}

/** Both stages. Called ahead of time (see preload.ts) so the models are usually loaded before Punch In is clicked. */
export function loadFaceApiModels(): Promise<void> {
  return Promise.all([loadDetectionModels(), loadRecognitionModel()]).then(() => undefined);
}

/** Explicit retry after a failure: starts a fresh attempt without a page reload; joins the work if already running. */
export function retryModelLoad(): Promise<void> {
  return loadFaceApiModels();
}

const GENERIC_LOAD_FAILURE = "Could not load face-recognition models. Check your connection and try again.";

/** Telemetry code + user-facing message for a model-load failure. */
export function describeModelLoadFailure(err: unknown): { code: string; message: string } {
  if (err instanceof ModelLoadError && err.reason === "timeout") {
    return { code: "models_timeout", message: "Downloading the face models is taking too long. Check your connection and try again." };
  }
  if (err instanceof ModelLoadError && err.reason === "self_test") {
    return { code: "models_self_test_failed", message: "Face verification couldn't start on this device. Please try again." };
  }
  return { code: "models_failed", message: GENERIC_LOAD_FAILURE };
}

/** Loading-panel text that matches what is really happening; the original text with the loader layer off. */
export function modelLoadingMessage(phase: "downloading" | "preparing"): string {
  if (!isFaceLoaderV2()) return "Downloading face models (first time only)…";
  return phase === "downloading" ? "Downloading face verification models…" : "Preparing face verification…";
}

/** Test-only: forget everything so each test starts from a cold loader. */
export function __resetModelLoaderForTests(): void {
  detectionPromise = null;
  detectionDownload = null;
  recognitionPromise = null;
  detectionReady = false;
  recognitionReady = false;
  progress = 0;
  __resetModelLoadStateForTests();
}

export { faceapi };
