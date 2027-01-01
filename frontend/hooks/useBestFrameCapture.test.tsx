// @vitest-environment jsdom
// The capture step: the second model's result is sent while the descriptors are still being computed, and a capture that
// fails afterwards never leaves that result behind for the next try.
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CaptureContext } from "@/lib/faceApi/livenessCaptureConfig";

const mocks = vi.hoisted(() => ({
  scan: vi.fn(), describe: vi.fn(), send: vi.fn(), extras: vi.fn(), wantsCrop: vi.fn(() => false), crop: vi.fn(() => "crop"),
}));

vi.mock("@/lib/faceApi/loadModels", () => ({
  faceapi: { TinyFaceDetectorOptions: class {} }, isRecognitionReady: () => true, loadRecognitionModel: vi.fn(),
}));
vi.mock("@/lib/faceApi/frameScan", () => ({
  scanQualityGatedFrame: mocks.scan, describeFrame: mocks.describe,
  facePosition: () => ({ landmarks: [], box: { x: 0, y: 0, width: 10, height: 10 } }),
}));
vi.mock("@/lib/faceApi/onnx/captureExtras", () => ({
  hasExtraModels: () => true, prepareExtraModels: async () => undefined, computeCaptureExtras: mocks.extras,
}));
vi.mock("@/lib/faceApi/onnx/sendSignals", async original => ({
  ...await original<typeof import("@/lib/faceApi/onnx/sendSignals")>(), sendCaptureSignals: mocks.send,
}));
vi.mock("@/lib/clientApi", () => ({ default: { post: vi.fn() } }));
vi.mock("@/lib/faceApi/serverCheckNotice", () => ({ shouldSendFaceCrop: mocks.wantsCrop }));
vi.mock("@/lib/faceApi/faceCrop", () => ({ encodeFaceCrop: mocks.crop }));

import { useBestFrameCapture } from "./useBestFrameCapture";

const SECOND = { shadowEmbedding: [1, 0], shadowModelVersion: "sface-2021dec" };
const descriptor = (value: number) => Array.from({ length: 128 }, () => value);

function setup(purpose: "verify" | "register" = "verify") {
  const telemetry = {
    recordFailure: vi.fn(), recordFlag: vi.fn(), recordStep: vi.fn(), recordGateScore: vi.fn(), recordDistance: vi.fn(),
    countFlag: vi.fn(), finish: vi.fn(),
  };
  const onCaptured = vi.fn();
  const setPhase = vi.fn();
  const context = {
    videoRef: { current: document.createElement("video") }, telemetryRef: { current: telemetry }, sessionRef: { current: 1 },
    captureSessionIdRef: { current: "session-one" }, onCapturedRef: { current: onCaptured }, setPhase, setErrorMessage: vi.fn(),
  } as unknown as CaptureContext; // only the members this step uses
  const { result } = renderHook(() => useBestFrameCapture(
    context, { framesToCapture: 3, normalizeLighting: false, minDetectionScore: 0.7, purpose },
    { showHint: vi.fn(), stopCamera: vi.fn(), failOnModels: vi.fn(), recordModelsWait: vi.fn() },
  ));
  return { capture: () => act(async () => { await result.current(1); }), context, onCaptured, setPhase, telemetry };
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.wantsCrop.mockReturnValue(false);
  mocks.scan.mockImplementation(async () => ({
    frame: document.createElement("canvas"), score: 1, reasons: [], codes: [], gateSample: null, quality: 0.9, distanceSample: null, face: {},
  }));
  mocks.describe.mockImplementation(async () => descriptor(0.1));
  mocks.extras.mockResolvedValue(SECOND);
  mocks.send.mockResolvedValue(true);
});

describe("useBestFrameCapture", () => {
  it("sends the second model's result while the pictures are still being described", async () => {
    const order: string[] = [];
    mocks.send.mockImplementation(async () => { order.push("sent"); return true; });
    mocks.describe.mockImplementation(async () => { await new Promise(r => setTimeout(r, 20)); order.push("described"); return descriptor(0.1); });
    const { capture, onCaptured } = setup();
    await capture();
    expect(order).toEqual(["sent", "described", "described", "described"]);
    expect(mocks.send).toHaveBeenCalledExactlyOnceWith("session-one", SECOND);
    expect(onCaptured).toHaveBeenCalledWith(expect.any(Array), 1, "session-one", expect.objectContaining({ frameCount: 3 }), SECOND);
  });

  it("hands the face back only after the server has the result", async () => {
    let arrived = false;
    mocks.send.mockImplementation(async () => { await new Promise(r => setTimeout(r, 40)); arrived = true; return true; });
    const { capture, onCaptured } = setup();
    onCaptured.mockImplementation(() => expect(arrived).toBe(true));
    await capture();
    expect(onCaptured).toHaveBeenCalledTimes(1);
  });

  it("a capture that fails after sending gives the next try a new session id", async () => {
    let value = 0;
    mocks.describe.mockImplementation(async () => descriptor(value += 0.5)); // the pictures disagree with each other
    const { capture, context, onCaptured, setPhase } = setup();
    await capture();
    expect(onCaptured).not.toHaveBeenCalled();
    expect(setPhase).toHaveBeenLastCalledWith("quality_failed");
    expect(context.captureSessionIdRef.current).not.toBe("session-one");
  });

  it("a result that is ready only after the capture failed is never sent", async () => {
    let value = 0;
    mocks.describe.mockImplementation(async () => descriptor(value += 0.5));
    mocks.extras.mockImplementation(async () => { await new Promise(r => setTimeout(r, 30)); return SECOND; });
    await setup().capture();
    await new Promise(r => setTimeout(r, 60));
    expect(mocks.send).not.toHaveBeenCalled();
  });

  it("sends nothing once the window was closed", async () => {
    const { capture, context, onCaptured } = setup();
    mocks.extras.mockImplementation(async () => { context.sessionRef.current = 2; return SECOND; });
    await capture();
    expect(mocks.send).not.toHaveBeenCalled();
    expect(onCaptured).not.toHaveBeenCalled();
  });

  it("with the face picture on, sends one request with both, and only after a finished capture", async () => {
    mocks.wantsCrop.mockReturnValue(true);
    const { capture } = setup();
    mocks.send.mockImplementation(async () => { expect(mocks.describe).toHaveBeenCalledTimes(3); return true; });
    await capture();
    expect(mocks.send).toHaveBeenCalledExactlyOnceWith("session-one", { ...SECOND, faceCrop: "crop" });
  });

  it("registration never sends signals; its result goes to the caller", async () => {
    const { capture, onCaptured } = setup("register");
    await capture();
    expect(mocks.send).not.toHaveBeenCalled();
    expect(onCaptured.mock.calls[0][4]).toEqual(SECOND);
  });
});
