import { describe, expect, it, vi } from "vitest";
import {
  DETECTOR_INPUT, FAST_DETECTOR_INPUT, PREFERRED_VIDEO, liveDetectorInput, openFaceCamera, prepareCameraBoost,
} from "./camera";

const stream = { id: "stream" } as unknown as MediaStream; // only identity matters here

function devices(impl: (constraints: MediaStreamConstraints) => Promise<MediaStream>) {
  const getUserMedia = vi.fn(impl);
  return { mediaDevices: { getUserMedia } as unknown as MediaDevices, getUserMedia };
}

describe("openFaceCamera", () => {
  it("asks for 640x480 at 30 fps with the capture flow V2 on", async () => {
    const { mediaDevices, getUserMedia } = devices(async () => stream);
    await expect(openFaceCamera(mediaDevices, true)).resolves.toBe(stream);
    expect(getUserMedia).toHaveBeenCalledWith({ video: PREFERRED_VIDEO });
  });

  it("falls back to the plain request when the camera refuses those constraints", async () => {
    const { mediaDevices, getUserMedia } = devices(async (c) => {
      if (c.video === PREFERRED_VIDEO) throw Object.assign(new Error("no"), { name: "OverconstrainedError" });
      return stream;
    });
    await expect(openFaceCamera(mediaDevices, true)).resolves.toBe(stream);
    expect(getUserMedia).toHaveBeenLastCalledWith({ video: { facingMode: "user" } });
  });

  it("does not retry a permission denial, so the caller can show the right screen", async () => {
    const denied = Object.assign(new Error("denied"), { name: "NotAllowedError" });
    const { mediaDevices, getUserMedia } = devices(async () => { throw denied; });
    await expect(openFaceCamera(mediaDevices, true)).rejects.toBe(denied);
    expect(getUserMedia).toHaveBeenCalledTimes(1);
  });

  it("uses the plain request with the capture flow V2 off", async () => {
    const { mediaDevices, getUserMedia } = devices(async () => stream);
    await openFaceCamera(mediaDevices, false);
    expect(getUserMedia).toHaveBeenCalledWith({ video: { facingMode: "user" } });
  });
});

describe("prepareCameraBoost", () => {
  it("is null (and never throws) for a camera with no brightness controls", async () => {
    const track = { getCapabilities: () => ({}), applyConstraints: vi.fn(), getSettings: () => ({}) };
    const plain = { getVideoTracks: () => [track] } as unknown as MediaStream;
    await expect(prepareCameraBoost(plain)).resolves.toBeNull();
    const broken = { getVideoTracks: () => { throw new Error("gone"); } } as unknown as MediaStream;
    await expect(prepareCameraBoost(broken)).resolves.toBeNull();
  });
});

describe("liveDetectorInput", () => {
  it("keeps the normal size on WebGL at a healthy frame rate", () => {
    expect(liveDetectorInput(DETECTOR_INPUT, "webgl", null)).toBe(DETECTOR_INPUT);
    expect(liveDetectorInput(DETECTOR_INPUT, "webgl", 20)).toBe(DETECTOR_INPUT);
  });

  it("drops to the cheaper size without WebGL or below the frame-rate floor", () => {
    expect(liveDetectorInput(DETECTOR_INPUT, "cpu", null)).toBe(FAST_DETECTOR_INPUT);
    expect(liveDetectorInput(DETECTOR_INPUT, "wasm", null)).toBe(FAST_DETECTOR_INPUT);
    expect(liveDetectorInput(DETECTOR_INPUT, "webgl", 5)).toBe(FAST_DETECTOR_INPUT);
  });

  it("ignores an unknown backend or a meaningless fps reading, and never goes back up", () => {
    expect(liveDetectorInput(DETECTOR_INPUT, "", Number.NaN)).toBe(DETECTOR_INPUT);
    expect(liveDetectorInput(DETECTOR_INPUT, "webgl", 0)).toBe(DETECTOR_INPUT);
    expect(liveDetectorInput(FAST_DETECTOR_INPUT, "webgl", 30)).toBe(FAST_DETECTOR_INPUT);
  });
});
