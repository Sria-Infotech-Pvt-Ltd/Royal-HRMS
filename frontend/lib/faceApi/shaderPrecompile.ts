// Compiles a face model's WebGL shaders in PARALLEL, ahead of its first use.
//
// Why: the first inference of each model compiles its ~100 shader programs one after another on the main thread. On a
// Windows laptop with an empty shader cache that measured 8.6 s (detector) + 5.4 s (landmarks) + 16.9 s (recognition),
// with the page frozen - the "half a minute" people saw at their first punch after a browser or driver update. Browsers
// can compile many programs at once (KHR_parallel_shader_compile), but the TensorFlow.js version face-api.js is built on
// asks for each program's status straight away, which forces them one by one.
//
// How: a THROWAWAY WebGL context runs the model once with its draw calls and status checks switched off, so every
// program is only handed to the browser. We wait (without blocking the page) until they are all compiled; the browser
// keeps the results in its shader cache, and the real warm-up that follows finds them there.
//
// Safety: the throwaway context has its own copy of the model, and only its own gl object is altered. The real models,
// weights and context are never touched, so descriptors cannot change. The part that switches TensorFlow's active
// backend is fully synchronous, so no other inference can run in between. Every failure is swallowed: the caller's
// normal warm-up then simply compiles the old way.
import * as faceapi from "face-api.js";
import { MODEL_URL } from "./modelFetch";

const SCRATCH_BACKEND = "webgl-precompile";
const POLL_MS = 25;
/** Give up waiting after this; the normal warm-up then takes over with whatever is compiled by then. */
const MAX_WAIT_MS = 20_000;

/** One model to compile ahead of time: a NEW instance (never one of faceapi.nets) and one forward pass of it. */
export interface PrecompileJob {
  /** face-api.js's file name for the weights, e.g. "face_recognition_model". */
  modelName: string;
  inputSize: number;
  run: (weights: faceapi.tf.NamedTensorMap, input: faceapi.NetInput) => void;
}

export const DETECTOR_JOB: PrecompileJob = {
  modelName: "tiny_face_detector_model",
  inputSize: 224,
  run: (weights, input) => {
    const net = new faceapi.TinyFaceDetector();
    net.loadFromWeightMap(weights);
    net.forwardInput(input, 224).dispose();
    net.dispose(false);
  },
};

export const LANDMARKS_JOB: PrecompileJob = {
  modelName: "face_landmark_68_model",
  inputSize: 112,
  run: (weights, input) => {
    const net = new faceapi.FaceLandmark68Net();
    net.loadFromWeightMap(weights);
    net.forwardInput(input).dispose();
    net.dispose(false);
  },
};

export const RECOGNITION_JOB: PrecompileJob = {
  modelName: "face_recognition_model",
  inputSize: 150,
  run: (weights, input) => {
    const net = new faceapi.FaceRecognitionNet();
    net.loadFromWeightMap(weights);
    net.forwardInput(input).dispose();
    net.dispose(false);
  },
};

const SCRATCH_ATTRIBUTES: WebGLContextAttributes = {
  alpha: false, antialias: false, premultipliedAlpha: false, preserveDrawingBuffer: false, depth: false, stencil: false,
};

/** Makes this one gl object hand programs over without waiting for them or drawing with them. */
function deferCompilation(gl: WebGL2RenderingContext, programs: WebGLProgram[]): void {
  const target = gl as unknown as Record<string, unknown>;
  const linkProgram = gl.linkProgram.bind(gl);
  const ignore = () => undefined;
  for (const name in gl) {
    if (/^(uniform|vertexAttrib|enableVertexAttrib)/.test(name)) target[name] = ignore;
  }
  target.useProgram = ignore;
  target.drawElements = ignore;
  target.deleteProgram = ignore; // removing the scratch backend must not cancel them; losing the context frees them
  target.getShaderParameter = () => true;
  target.getProgramParameter = () => true;
  target.getUniformLocation = () => null;
  target.getAttribLocation = () => -1;
  target.linkProgram = (program: WebGLProgram) => { programs.push(program); linkProgram(program); };
}

interface PreparedJob { job: PrecompileJob; weights: faceapi.tf.NamedTensorMap; input: faceapi.NetInput }

/** Runs the jobs on the scratch backend. Synchronous on purpose - see the header. */
function recordPrograms(gl: WebGL2RenderingContext, prepared: PreparedJob[]): void {
  const { tf } = faceapi;
  const previous = tf.getBackend();
  // Kernels are registered per backend NAME, so the scratch backend needs its own registrations of the WebGL ones.
  const kernels = tf.getKernelsForBackend(previous).map(kernel => ({ ...kernel, backendName: SCRATCH_BACKEND }));
  try {
    kernels.forEach(kernel => tf.registerKernel(kernel));
    tf.registerBackend(SCRATCH_BACKEND, () => new tf.webgl.MathBackendWebGL(new tf.webgl.GPGPUContext(gl as unknown as WebGLRenderingContext)), 0);
    void tf.setBackend(SCRATCH_BACKEND); // takes effect synchronously: the factory above is not async
    prepared.forEach(({ job, weights, input }) => job.run(weights, input));
  } finally {
    void tf.setBackend(previous);
    tf.removeBackend(SCRATCH_BACKEND);
    kernels.forEach(kernel => tf.unregisterKernel(kernel.kernelName, SCRATCH_BACKEND));
  }
}

function createScratchContext(): WebGL2RenderingContext | null {
  if (typeof OffscreenCanvas === "undefined") return null;
  return new OffscreenCanvas(1, 1).getContext("webgl2", SCRATCH_ATTRIBUTES);
}

/**
 * Hands every shader of `jobs` to the browser at once and resolves when they are compiled. Never throws; resolves
 * false (having changed nothing) when the browser cannot do it - no WebGL 2, no parallel compilation - or on any error.
 */
export async function precompileShaders(jobs: PrecompileJob[], makeInput: (size: number) => HTMLCanvasElement): Promise<boolean> {
  let gl: WebGL2RenderingContext | null = null;
  try {
    const { tf } = faceapi;
    if (tf.getBackend() !== "webgl" || tf.ENV.getNumber("WEBGL_VERSION") !== 2) return false;
    gl = createScratchContext();
    const parallel = gl?.getExtension("KHR_parallel_shader_compile") as { COMPLETION_STATUS_KHR: number } | null | undefined;
    if (!gl || !parallel) return false;

    const prepared = await Promise.all(jobs.map(async (job): Promise<PreparedJob> => ({
      job,
      weights: await faceapi.loadWeightMap(MODEL_URL, job.modelName), // from the browser cache: already downloaded
      input: await faceapi.toNetInput(makeInput(job.inputSize)),
    })));

    const programs: WebGLProgram[] = [];
    const isCompiled = gl.getProgramParameter.bind(gl);
    deferCompilation(gl, programs);
    recordPrograms(gl, prepared);

    const deadline = performance.now() + MAX_WAIT_MS;
    let next = 0; // programs before this index are known to be compiled
    while (performance.now() < deadline) {
      while (next < programs.length && isCompiled(programs[next], parallel.COMPLETION_STATUS_KHR)) next += 1;
      if (next >= programs.length) return programs.length > 0;
      await new Promise(resolve => setTimeout(resolve, POLL_MS));
    }
    return false;
  } catch (err: unknown) {
    console.warn("[shaderPrecompile] skipped:", err);
    return false;
  } finally {
    gl?.getExtension("WEBGL_lose_context")?.loseContext(); // free the scratch context at once
  }
}
