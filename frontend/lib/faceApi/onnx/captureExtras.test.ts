import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LoadedModel } from "./runtime";
import type { OnnxModelManifest } from "./manifest";

const getModel = vi.fn();
vi.mock("./runtime", () => ({ getModel: (...args: unknown[]) => getModel(...args) }));
vi.mock("./crops", () => ({
  alignedCropPixels: () => new Uint8ClampedArray(4 * 112 * 112),
  boxCropPixels: () => new Uint8ClampedArray(4 * 80 * 80),
}));

import { computeCaptureExtras, hasExtraModels, prepareExtraModels, type BestFrameFace } from "./captureExtras";

const FACE = { frame: {} as HTMLCanvasElement, landmarks: [], box: { x: 0, y: 0, width: 10, height: 10 } } as BestFrameFace;

function manifest(task: "recognition" | "passive_liveness", version: string): OnnxModelManifest {
  return {
    id: version, version, licence: "Apache-2.0", file: "m.onnx", task, crop: task === "recognition" ? "arcface_112" : "face_box",
    cropScale: 2.7, realClassIndex: 1,
    input: task === "recognition"
      ? { width: 112, height: 112, order: "RGB", mean: [127.5, 127.5, 127.5], std: [128, 128, 128] }
      : { width: 80, height: 80, order: "BGR", mean: [0, 0, 0], std: [1, 1, 1] },
  };
}

function model(task: "recognition" | "passive_liveness", version: string, output: number[]): LoadedModel {
  return { manifest: manifest(task, version), run: vi.fn(async () => Float32Array.from(output)) };
}

beforeEach(() => {
  getModel.mockReset();
  vi.stubEnv("NEXT_PUBLIC_FACE_SHADOW_MODEL_MANIFEST", "/models/v2/manifest.json");
  vi.stubEnv("NEXT_PUBLIC_FACE_PASSIVE_LIVENESS_MANIFEST", "/models/fas/manifest.json");
});
afterEach(() => { vi.unstubAllEnvs(); vi.useRealTimers(); });

describe("computeCaptureExtras", () => {
  it("returns a unit-length new-model descriptor and a passive liveness score", async () => {
    getModel.mockImplementation(async (url: string) => url.includes("v2")
      ? model("recognition", "v2-int8", Array.from({ length: 128 }, () => 2))
      : model("passive_liveness", "fas-v1", [0, 3, 0]));
    const extras = await computeCaptureExtras(FACE);
    expect(extras.shadowModelVersion).toBe("v2-int8");
    expect(extras.shadowEmbedding).toHaveLength(128);
    expect(Math.hypot(...(extras.shadowEmbedding ?? []))).toBeCloseTo(1, 6);
    expect(extras.passiveLivenessModel).toBe("fas-v1");
    expect(extras.passiveLivenessScore).toBeGreaterThan(0.9);
  });

  it("leaves a signal out (and reports why) when its model fails or answers nonsense - never throws", async () => {
    getModel.mockImplementation(async (url: string) => {
      if (url.includes("v2")) return model("recognition", "v2", [1, 2]);   // too short to be a descriptor
      throw new Error("404");
    });
    const issues: string[] = [];
    const extras = await computeCaptureExtras(FACE, code => issues.push(code));
    expect(extras).toEqual({});
    expect(issues.sort()).toEqual(["passive_unavailable", "shadow_invalid"]);
  });

  it("a model configured for the wrong task is never used", async () => {
    getModel.mockImplementation(async () => model("passive_liveness", "x", [0, 1]));
    vi.stubEnv("NEXT_PUBLIC_FACE_PASSIVE_LIVENESS_MANIFEST", "");
    const extras = await computeCaptureExtras(FACE);
    expect(extras.shadowEmbedding).toBeUndefined();
  });

  it("gives up on a model that takes too long", async () => {
    vi.useFakeTimers();
    getModel.mockImplementation(() => new Promise(() => undefined));
    const issues: string[] = [];
    const pending = computeCaptureExtras(FACE, code => issues.push(code));
    await vi.advanceTimersByTimeAsync(2600);
    expect(await pending).toEqual({});
    expect(issues.sort()).toEqual(["passive_unavailable", "shadow_unavailable"]);
  });

  it("prepareExtraModels waits for a slow download, but never longer than asked and never throws", async () => {
    vi.useFakeTimers();
    let isDone = false;
    getModel.mockImplementation(() => new Promise(() => undefined));
    void prepareExtraModels(5000).then(() => { isDone = true; });
    await vi.advanceTimersByTimeAsync(4900);
    expect(isDone).toBe(false);
    await vi.advanceTimersByTimeAsync(200);
    expect(isDone).toBe(true);
    getModel.mockRejectedValue(new Error("404"));
    await expect(prepareExtraModels()).resolves.toBeUndefined();
  });

  it("prepareExtraModels downloads nothing when no model is configured", async () => {
    vi.stubEnv("NEXT_PUBLIC_FACE_SHADOW_MODEL_MANIFEST", "");
    vi.stubEnv("NEXT_PUBLIC_FACE_PASSIVE_LIVENESS_MANIFEST", "");
    await prepareExtraModels();
    expect(getModel).not.toHaveBeenCalled();
  });

  it("nothing is configured: no extra models", () => {
    vi.stubEnv("NEXT_PUBLIC_FACE_SHADOW_MODEL_MANIFEST", "");
    vi.stubEnv("NEXT_PUBLIC_FACE_PASSIVE_LIVENESS_MANIFEST", "");
    expect(hasExtraModels()).toBe(false);
  });
});
