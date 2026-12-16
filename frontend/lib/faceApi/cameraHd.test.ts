import { describe, expect, it, vi } from "vitest";
import { HD_VIDEO, PREFERRED_VIDEO, openFaceCamera } from "./camera";

// Plan Phase 1B: the HD request (NEXT_PUBLIC_FACE_HD_CAMERA) and its fallbacks.
const stream = { id: "stream" } as unknown as MediaStream; // only identity matters here
const overconstrained = () => Object.assign(new Error("no"), { name: "OverconstrainedError" });

function devices(impl: (constraints: MediaStreamConstraints) => Promise<MediaStream>) {
  const getUserMedia = vi.fn(impl);
  return { mediaDevices: { getUserMedia } as unknown as MediaDevices, getUserMedia };
}

describe("openFaceCamera with HD", () => {
  it("asks for 1280x720 first", async () => {
    const { mediaDevices, getUserMedia } = devices(async () => stream);
    await expect(openFaceCamera(mediaDevices, true, true)).resolves.toBe(stream);
    expect(getUserMedia).toHaveBeenCalledTimes(1);
    expect(getUserMedia).toHaveBeenCalledWith({ video: HD_VIDEO });
  });

  it("falls back to 640x480 when the camera refuses HD", async () => {
    const { mediaDevices, getUserMedia } = devices(async (c) => {
      if (c.video === HD_VIDEO) throw overconstrained();
      return stream;
    });
    await expect(openFaceCamera(mediaDevices, true, true)).resolves.toBe(stream);
    expect(getUserMedia).toHaveBeenLastCalledWith({ video: PREFERRED_VIDEO });
  });

  it("falls back to the plain request when both sized requests are refused", async () => {
    const { mediaDevices, getUserMedia } = devices(async (c) => {
      if (c.video === HD_VIDEO || c.video === PREFERRED_VIDEO) throw overconstrained();
      return stream;
    });
    await expect(openFaceCamera(mediaDevices, true, true)).resolves.toBe(stream);
    expect(getUserMedia).toHaveBeenCalledTimes(3);
    expect(getUserMedia).toHaveBeenLastCalledWith({ video: { facingMode: "user" } });
  });

  it("never retries a permission denial", async () => {
    const denied = Object.assign(new Error("denied"), { name: "NotAllowedError" });
    const { mediaDevices, getUserMedia } = devices(async () => { throw denied; });
    await expect(openFaceCamera(mediaDevices, true, true)).rejects.toBe(denied);
    expect(getUserMedia).toHaveBeenCalledTimes(1);
  });

  it("is ignored with the capture flow V2 off (the original plain request)", async () => {
    const { mediaDevices, getUserMedia } = devices(async () => stream);
    await openFaceCamera(mediaDevices, false, true);
    expect(getUserMedia).toHaveBeenCalledWith({ video: { facingMode: "user" } });
  });

  it("without HD the request is exactly as before", async () => {
    const { mediaDevices, getUserMedia } = devices(async () => stream);
    await openFaceCamera(mediaDevices, true);
    expect(getUserMedia).toHaveBeenCalledTimes(1);
    expect(getUserMedia).toHaveBeenCalledWith({ video: PREFERRED_VIDEO });
  });
});
