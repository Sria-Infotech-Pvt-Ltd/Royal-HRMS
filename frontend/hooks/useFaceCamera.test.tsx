// @vitest-environment jsdom
// The preview must not wait for the camera's brightness control or the screen wake lock, and neither may outlive the camera.
import { renderHook, act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const openFaceCamera = vi.fn();
const prepareCameraBoost = vi.fn();
vi.mock("@/lib/faceApi/loadModels", () => ({ faceapi: { TinyFaceDetectorOptions: class {} } }));
vi.mock("@/lib/faceApi/camera", async importOriginal => ({
  ...(await importOriginal<typeof import("@/lib/faceApi/camera")>()),
  openFaceCamera: () => openFaceCamera(), prepareCameraBoost: () => prepareCameraBoost(),
}));

import { useFaceCamera } from "./useFaceCamera";
import type { CaptureContext } from "@/lib/faceApi/livenessCaptureConfig";

function setup() {
  const ref = <T,>(current: T) => ({ current });
  const play = vi.fn(async () => undefined);
  const context = {
    videoRef: ref({ srcObject: null, play, videoWidth: 640, videoHeight: 480 }), rafRef: ref(null),
    telemetryRef: ref(new Proxy({}, { get: () => () => undefined })), setPhase: vi.fn(), setErrorMessage: vi.fn(),
  } as unknown as CaptureContext; // only the members the camera part reads
  return { play, hook: renderHook(() => useFaceCamera(context)).result };
}

describe("useFaceCamera", () => {
  const stopTrack = vi.fn();
  const request = vi.fn();
  beforeEach(() => {
    stopTrack.mockClear();
    openFaceCamera.mockResolvedValue({ getTracks: () => [{ stop: stopTrack }] });
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });
  });
  afterEach(() => { vi.clearAllMocks(); });

  it("shows the preview although brightness control and wake lock never answer", async () => {
    prepareCameraBoost.mockReturnValue(new Promise(() => undefined));
    request.mockReturnValue(new Promise(() => undefined));
    const { play, hook } = setup();
    await expect(hook.current.startCamera(() => false)).resolves.toBe(true);
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("releases a wake lock that arrives after the camera was closed", async () => {
    prepareCameraBoost.mockResolvedValue(null);
    let grant: (lock: { release: () => Promise<void> }) => void = () => undefined;
    request.mockReturnValue(new Promise(resolve => { grant = resolve; }));
    const { hook } = setup();
    await hook.current.startCamera(() => false);
    hook.current.stopCamera();
    const release = vi.fn(async () => undefined);
    await act(async () => { grant({ release }); });
    expect(release).toHaveBeenCalledTimes(1);
    expect(stopTrack).toHaveBeenCalled();
  });

  it("a refused wake lock does not stop the camera", async () => {
    prepareCameraBoost.mockResolvedValue(null);
    request.mockRejectedValue(new Error("denied"));
    const { hook } = setup();
    await expect(hook.current.startCamera(() => false)).resolves.toBe(true);
  });
});
