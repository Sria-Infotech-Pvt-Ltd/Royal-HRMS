// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// face-api.js is replaced by a controllable fake: loading always succeeds, and the recognition net's output is set
// per test (a valid 128-value vector by default) so the self-test can be exercised.
let recognitionOutput: ArrayLike<number> = new Float32Array(128).fill(0.1);
const events: string[] = [];
vi.mock("face-api.js", () => {
  class TinyFaceDetectorOptions { constructor(public options: unknown) {} }
  const net = (name: string) => ({ loadFromUri: vi.fn(async () => { events.push(`load:${name}`); }) });
  return {
    TinyFaceDetectorOptions,
    tinyFaceDetector: vi.fn(async () => { events.push("warm:detector"); return []; }),
    nets: {
      tinyFaceDetector: net("detector"),
      faceLandmark68Net: { ...net("landmarks"), detectLandmarks: vi.fn(async () => undefined) },
      faceRecognitionNet: { ...net("recognition"), computeFaceDescriptor: vi.fn(async () => recognitionOutput) },
    },
  };
});

import {
  __resetModelLoaderForTests, describeModelLoadFailure, getModelLoadInfo, isRecognitionReady, loadDetectionModels,
  loadFaceApiModels, loadRecognitionModel, modelLoadingMessage, retryModelLoad,
} from "./loadModels";
import { MODEL_STALL_TIMEOUT_MS } from "./modelFetch";

type Handler = (name: string, init: RequestInit) => Promise<Response>;
let handler: Handler;
const requested: string[] = [];

function ok(): Promise<Response> {
  return Promise.resolve(new Response(new Uint8Array(16)));
}
/** A request that never answers until its AbortSignal fires (a stalled download). */
function stalled(init: RequestInit): Promise<Response> {
  return new Promise((_, reject) => {
    init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });
}

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_FACE_LOADER_V2", "");
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  __resetModelLoaderForTests();
  recognitionOutput = new Float32Array(128).fill(0.1);
  events.length = 0;
  requested.length = 0;
  handler = () => ok();
  vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => {
    const name = String(url).split("/").pop() ?? "";
    requested.push(name);
    events.push(`fetch:${name}`);
    return handler(name, init);
  }));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("loader state", () => {
  it("goes idle -> loading -> ready once both stages are in", async () => {
    expect(getModelLoadInfo().state).toBe("idle");
    const done = loadFaceApiModels();
    expect(getModelLoadInfo().state).toBe("loading");
    await done;
    expect(getModelLoadInfo().state).toBe("ready");
    expect(isRecognitionReady()).toBe(true);
  });

  it("shares one load between callers (no file is fetched twice)", async () => {
    await Promise.all([loadFaceApiModels(), loadDetectionModels(), loadRecognitionModel()]);
    expect(new Set(requested).size).toBe(requested.length);
    expect(requested).toHaveLength(7);
  });
});

describe("fetch reliability (loader layer on)", () => {
  it("a stalled file is aborted after the no-progress timeout and retried once", async () => {
    vi.useFakeTimers();
    let firstShard = true;
    handler = (name, init) => {
      if (name === "tiny_face_detector_model-shard1" && firstShard) { firstShard = false; return stalled(init); }
      return ok();
    };
    const done = loadDetectionModels();
    await vi.advanceTimersByTimeAsync(MODEL_STALL_TIMEOUT_MS + 10);
    await done;
    expect(requested.filter(n => n === "tiny_face_detector_model-shard1")).toHaveLength(2);
    expect(getModelLoadInfo().state).not.toBe("failed");
  });

  it("a file that stalls twice fails with a timeout and the right message", async () => {
    vi.useFakeTimers();
    handler = (name, init) => (name === "tiny_face_detector_model-shard1" ? stalled(init) : ok());
    const done = loadDetectionModels();
    const outcome = done.then(() => null, (err: unknown) => err);
    await vi.advanceTimersByTimeAsync(2 * MODEL_STALL_TIMEOUT_MS + 50);
    const err = await outcome;
    expect(getModelLoadInfo()).toMatchObject({ state: "failed", failureReason: "timeout" });
    expect(describeModelLoadFailure(err).code).toBe("models_timeout");
  });

  it("retries a 5xx once, but fails a 4xx at once", async () => {
    let calls = 0;
    handler = (name) => {
      if (name !== "face_landmark_68_model-shard1") return ok();
      calls += 1;
      return Promise.resolve(new Response("", { status: calls === 1 ? 503 : 200 }));
    };
    await loadDetectionModels();
    expect(calls).toBe(2);

    __resetModelLoaderForTests();
    calls = 0;
    handler = (name) => {
      if (name !== "face_landmark_68_model-shard1") return ok();
      calls += 1;
      return Promise.resolve(new Response("<html>", { status: 404 }));
    };
    await expect(loadDetectionModels()).rejects.toThrow(/404/);
    expect(calls).toBe(1);
    expect(getModelLoadInfo()).toMatchObject({ state: "failed", failureReason: "http" });
  });

  it("an explicit retry after a failure starts a fresh attempt and can succeed", async () => {
    handler = (name) => (name === "face_landmark_68_model-shard1" ? Promise.resolve(new Response("", { status: 404 })) : ok());
    await expect(loadFaceApiModels()).rejects.toThrow();
    handler = () => ok();
    await retryModelLoad();
    expect(getModelLoadInfo().state).toBe("ready");
  });
});

describe("recognition self-test", () => {
  it("a model whose output is not 128 finite values is refused, so no capture can start", async () => {
    recognitionOutput = new Float32Array(64);
    const err = await loadFaceApiModels().then(() => null, (e: unknown) => e);
    expect(getModelLoadInfo()).toMatchObject({ state: "failed", failureReason: "self_test" });
    expect(isRecognitionReady()).toBe(false);
    expect(describeModelLoadFailure(err).code).toBe("models_self_test_failed");
  });

  it("with the loader layer switched off, the old unchecked warm-up is used", async () => {
    vi.stubEnv("NEXT_PUBLIC_FACE_LOADER_V2", "0");
    recognitionOutput = new Float32Array(64);
    await loadFaceApiModels();
    expect(isRecognitionReady()).toBe(true);
  });
});

describe("download order", () => {
  it("layer on: the recognition download starts before the detector warm-up finishes", async () => {
    await loadFaceApiModels();
    expect(events.indexOf("fetch:face_recognition_model-shard1")).toBeLessThan(events.indexOf("warm:detector"));
    expect(events.indexOf("load:recognition")).toBeGreaterThan(events.indexOf("warm:detector"));
  });

  it("layer off: the recognition download waits for the detector stage", async () => {
    vi.stubEnv("NEXT_PUBLIC_FACE_LOADER_V2", "0");
    await loadFaceApiModels();
    expect(events.indexOf("fetch:face_recognition_model-shard1")).toBeGreaterThan(events.indexOf("warm:detector"));
  });
});

describe("loading text", () => {
  it("says Downloading only while bytes move, and keeps the old text with the layer off", () => {
    expect(modelLoadingMessage("downloading")).toBe("Downloading face verification models…");
    expect(modelLoadingMessage("preparing")).toBe("Preparing face verification…");
    vi.stubEnv("NEXT_PUBLIC_FACE_LOADER_V2", "0");
    expect(modelLoadingMessage("downloading")).toBe("Downloading face models (first time only)…");
  });

  it("reports the downloading phase only after a request has been pending for a moment", async () => {
    vi.useFakeTimers();
    let release: (() => void) | undefined;
    handler = (name) => (name === "tiny_face_detector_model-shard1"
      ? new Promise(resolve => { release = () => resolve(new Response(new Uint8Array(4))); })
      : ok());
    const done = loadDetectionModels();
    await vi.advanceTimersByTimeAsync(100);
    expect(getModelLoadInfo().phase).toBe("preparing");
    await vi.advanceTimersByTimeAsync(300);
    expect(getModelLoadInfo().phase).toBe("downloading");
    release?.();
    await done;
    expect(getModelLoadInfo().phase).toBe("preparing");
  });
});
