// Optional extra signals computed on the best captured frame, sent with the punch (never with registration's main
// descriptor, which stays face-api.js):
//   * shadow embedding  - the new recognition model's descriptor (plan Phase 3: runs silently, the server logs it and
//                         builds the new reference; it decides only once the operator switches it to primary);
//   * passive liveness  - a photo / screen-replay score (plan Phase 2: logged; enforced only if the server is told to).
// Each is configured by a manifest URL (NEXT_PUBLIC_FACE_SHADOW_MODEL_MANIFEST / NEXT_PUBLIC_FACE_PASSIVE_LIVENESS_MANIFEST).
// Unset = off, and nothing extra is downloaded. Any failure or a slow device simply leaves that signal out: these can
// never block or fail a punch on the device - the server decides what a missing signal means.
import { l2Normalize, pixelsToTensor, softmax, type Point } from "@/lib/faceApi/onnx/align";
import { alignedCropPixels, boxCropPixels } from "@/lib/faceApi/onnx/crops";
import { getModel, type LoadedModel } from "@/lib/faceApi/onnx/runtime";

export interface CaptureExtras {
  shadowEmbedding?: number[];
  shadowModelVersion?: string;
  passiveLivenessScore?: number;
  passiveLivenessModel?: string;
}

export interface BestFrameFace {
  frame: HTMLCanvasElement;
  landmarks: Point[];
  box: { x: number; y: number; width: number; height: number };
}

export const EXTRA_MODEL_TIMEOUT_MS = 2500;
/** The longest a capture waits for the extra models' first download (once per browser; cached afterwards). */
export const EXTRA_MODEL_LOAD_WAIT_MS = 20_000;
const MIN_EMBEDDING_LENGTH = 64;
const MAX_EMBEDDING_LENGTH = 1024;

export function shadowManifestUrl(): string {
  return process.env.NEXT_PUBLIC_FACE_SHADOW_MODEL_MANIFEST ?? "";
}

export function passiveLivenessManifestUrl(): string {
  return process.env.NEXT_PUBLIC_FACE_PASSIVE_LIVENESS_MANIFEST ?? "";
}

export function hasExtraModels(): boolean {
  return Boolean(shadowManifestUrl() || passiveLivenessManifestUrl());
}

/**
 * Starts loading the configured extra models ahead of the capture and resolves once they are in (or failed, or the
 * wait is over). Shared with the capture itself, so nothing is loaded twice. Never rejects; a no-op when none is set.
 */
export async function prepareExtraModels(maxWaitMs: number = EXTRA_MODEL_LOAD_WAIT_MS): Promise<void> {
  const urls = [shadowManifestUrl(), passiveLivenessManifestUrl()].filter(Boolean);
  if (!urls.length) return;
  await withTimeout(Promise.all(urls.map(url => getModel(url).then(() => undefined, () => undefined))), maxWaitMs)
    .catch(() => undefined);
}

function withTimeout<T>(work: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), ms);
    work.then(value => { clearTimeout(timer); resolve(value); }, error => { clearTimeout(timer); reject(error); });
  });
}

async function shadowEmbedding(model: LoadedModel, face: BestFrameFace): Promise<number[] | null> {
  const { input, task } = model.manifest;
  if (task !== "recognition") return null;
  const pixels = alignedCropPixels(face.frame, face.landmarks, input.width, input.height);
  const output = await model.run(pixelsToTensor(pixels, input.width, input.height, input.order, input.mean, input.std));
  const embedding = l2Normalize(output);
  const isValid = embedding.length >= MIN_EMBEDDING_LENGTH && embedding.length <= MAX_EMBEDDING_LENGTH
    && embedding.every(Number.isFinite);
  return isValid ? embedding : null;
}

async function passiveLivenessScore(model: LoadedModel, face: BestFrameFace): Promise<number | null> {
  const { input, task, cropScale, realClassIndex } = model.manifest;
  if (task !== "passive_liveness") return null;
  const pixels = boxCropPixels(face.frame, face.box, cropScale, input.width, input.height);
  const probabilities = softmax(await model.run(pixelsToTensor(pixels, input.width, input.height, input.order, input.mean, input.std)));
  const score = probabilities[realClassIndex];
  return Number.isFinite(score) ? score : null;
}

/** Never rejects. `onIssue` receives a short code per signal that could not be produced (diagnostics only). */
export async function computeCaptureExtras(face: BestFrameFace, onIssue: (code: string) => void = () => undefined): Promise<CaptureExtras> {
  const extras: CaptureExtras = {};
  const shadowUrl = shadowManifestUrl();
  const passiveUrl = passiveLivenessManifestUrl();
  const jobs: Promise<void>[] = [];
  if (shadowUrl) {
    jobs.push(withTimeout(getModel(shadowUrl).then(async model => {
      const embedding = await shadowEmbedding(model, face);
      if (!embedding) { onIssue("shadow_invalid"); return; }
      extras.shadowEmbedding = embedding;
      extras.shadowModelVersion = model.manifest.version;
    }), EXTRA_MODEL_TIMEOUT_MS).catch(() => onIssue("shadow_unavailable")));
  }
  if (passiveUrl) {
    jobs.push(withTimeout(getModel(passiveUrl).then(async model => {
      const score = await passiveLivenessScore(model, face);
      if (score === null) { onIssue("passive_invalid"); return; }
      extras.passiveLivenessScore = Math.round(score * 10000) / 10000;
      extras.passiveLivenessModel = model.manifest.version;
    }), EXTRA_MODEL_TIMEOUT_MS).catch(() => onIssue("passive_unavailable")));
  }
  await Promise.all(jobs);
  return extras;
}
