// Describes an extra ONNX face model (the new recognition model of plan Phase 3, the passive photo/screen check of
// Phase 2) so the code never hard-codes one model's quirks. A manifest is a small JSON file next to the .onnx file:
//
//   {
//     "id": "sface-int8", "version": "sface-2021dec-int8", "licence": "Apache-2.0", "file": "model.onnx",
//     "task": "recognition" | "passive_liveness",
//     "input": { "width": 112, "height": 112, "order": "RGB", "mean": [127.5,127.5,127.5], "std": [128,128,128] },
//     "crop": "arcface_112" | "face_box", "cropScale": 2.7,           // cropScale only for "face_box"
//     "realClassIndex": 1                                              // only for passive_liveness (softmax output)
//   }
//
// Only a model whose licence allows commercial use may be deployed (InsightFace's released weights do NOT): the
// manifest's "licence" is recorded with every capture, so what produced a reference is always traceable.

export type ModelTask = "recognition" | "passive_liveness";
export type CropKind = "arcface_112" | "face_box";

export interface OnnxModelManifest {
  id: string;
  version: string;
  licence: string;
  /** Model file, relative to the manifest URL. */
  file: string;
  task: ModelTask;
  input: { width: number; height: number; order: "RGB" | "BGR"; mean: [number, number, number]; std: [number, number, number] };
  crop: CropKind;
  cropScale: number;
  realClassIndex: number;
}

export class ManifestError extends Error {}

function isTriple(value: unknown): value is [number, number, number] {
  return Array.isArray(value) && value.length === 3 && value.every(v => typeof v === "number" && Number.isFinite(v));
}

function text(record: Record<string, unknown>, key: string, pattern: RegExp): string {
  const value = record[key];
  if (typeof value !== "string" || !pattern.test(value)) throw new ManifestError(`manifest.${key} is missing or invalid`);
  return value;
}

const SAFE_ID = /^[A-Za-z0-9._-]{1,50}$/;
const SAFE_FILE = /^[A-Za-z0-9._-]{1,100}\.onnx$/;   // a plain file name next to the manifest - no paths, no URLs

export function parseManifest(json: unknown): OnnxModelManifest {
  if (!json || typeof json !== "object") throw new ManifestError("manifest is not an object");
  const record = json as Record<string, unknown>;
  const task = record.task;
  if (task !== "recognition" && task !== "passive_liveness") throw new ManifestError("manifest.task is invalid");
  const crop = record.crop;
  if (crop !== "arcface_112" && crop !== "face_box") throw new ManifestError("manifest.crop is invalid");
  const input = record.input as Record<string, unknown> | undefined;
  if (!input || typeof input !== "object") throw new ManifestError("manifest.input is missing");
  const width = Number(input.width), height = Number(input.height);
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 16 || height < 16 || width > 512 || height > 512) {
    throw new ManifestError("manifest.input size is invalid");
  }
  if (input.order !== "RGB" && input.order !== "BGR") throw new ManifestError("manifest.input.order is invalid");
  if (!isTriple(input.mean) || !isTriple(input.std) || input.std.some(v => v === 0)) {
    throw new ManifestError("manifest.input mean/std are invalid");
  }
  const cropScale = record.cropScale === undefined ? 1 : Number(record.cropScale);
  if (!Number.isFinite(cropScale) || cropScale < 1 || cropScale > 4) throw new ManifestError("manifest.cropScale is invalid");
  const realClassIndex = record.realClassIndex === undefined ? 1 : Number(record.realClassIndex);
  if (!Number.isInteger(realClassIndex) || realClassIndex < 0 || realClassIndex > 9) {
    throw new ManifestError("manifest.realClassIndex is invalid");
  }
  return {
    id: text(record, "id", SAFE_ID),
    version: text(record, "version", SAFE_ID),
    licence: text(record, "licence", /^[A-Za-z0-9.+ -]{2,40}$/),
    file: text(record, "file", SAFE_FILE),
    task, crop, cropScale, realClassIndex,
    input: { width, height, order: input.order, mean: input.mean, std: input.std },
  };
}

/** The model file's URL: always next to the manifest (same origin, same folder). */
export function modelFileUrl(manifestUrl: string, manifest: OnnxModelManifest): string {
  const folder = manifestUrl.slice(0, manifestUrl.lastIndexOf("/") + 1);
  return `${folder}${manifest.file}`;
}
