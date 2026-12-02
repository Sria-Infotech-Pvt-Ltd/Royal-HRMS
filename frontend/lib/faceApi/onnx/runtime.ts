// Loads ONNX Runtime Web only when an extra face model is actually configured (dynamic import - nothing is downloaded
// otherwise), then one InferenceSession per model: WebGPU where the browser has it, WebAssembly everywhere else.
// The runtime's own .wasm files are served from our origin (NEXT_PUBLIC_FACE_ORT_WASM_PATH, default /ort/ - copied
// there by scripts/copy-ort-wasm.mjs before every build), never from a third-party CDN.
import type * as OrtNamespace from "onnxruntime-web";
import { modelFileUrl, parseManifest, type OnnxModelManifest } from "@/lib/faceApi/onnx/manifest";

type Ort = typeof OrtNamespace;

export interface LoadedModel {
  manifest: OnnxModelManifest;
  run: (input: Float32Array) => Promise<Float32Array>;
}

const WASM_PATH = process.env.NEXT_PUBLIC_FACE_ORT_WASM_PATH || "/ort/";
let ortPromise: Promise<Ort> | null = null;
const models = new Map<string, Promise<LoadedModel>>();

function loadOrt(): Promise<Ort> {
  if (!ortPromise) {
    ortPromise = import("onnxruntime-web").then(ort => {
      ort.env.wasm.wasmPaths = WASM_PATH;
      ort.env.wasm.numThreads = 1; // cross-origin isolation is not set up; single-threaded WASM needs none
      return ort;
    });
    ortPromise.catch(() => { ortPromise = null; }); // allow a later retry
  }
  return ortPromise;
}

async function createSession(ort: Ort, url: string): Promise<OrtNamespace.InferenceSession> {
  try {
    return await ort.InferenceSession.create(url, { executionProviders: ["webgpu", "wasm"] });
  } catch {
    return ort.InferenceSession.create(url, { executionProviders: ["wasm"] });
  }
}

async function loadModel(manifestUrl: string): Promise<LoadedModel> {
  const response = await fetch(manifestUrl, { credentials: "same-origin" });
  if (!response.ok) throw new Error(`manifest ${response.status}`);
  const manifest = parseManifest(await response.json());
  const ort = await loadOrt();
  const session = await createSession(ort, modelFileUrl(manifestUrl, manifest));
  const inputName = session.inputNames[0];
  const outputName = session.outputNames[0];
  const dims = [1, 3, manifest.input.height, manifest.input.width];
  return {
    manifest,
    run: async (input: Float32Array) => {
      const outputs = await session.run({ [inputName]: new ort.Tensor("float32", input, dims) });
      return outputs[outputName].data as Float32Array;
    },
  };
}

/** One shared load per manifest URL; a failed load is forgotten so the next capture can try again. */
export function getModel(manifestUrl: string): Promise<LoadedModel> {
  let pending = models.get(manifestUrl);
  if (!pending) {
    pending = loadModel(manifestUrl);
    models.set(manifestUrl, pending);
    pending.catch(() => models.delete(manifestUrl));
  }
  return pending;
}

export function __resetOnnxModelsForTests(): void {
  models.clear();
  ortPromise = null;
}
