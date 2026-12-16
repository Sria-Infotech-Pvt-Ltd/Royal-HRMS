// @vitest-environment jsdom
// Regression (found on the manual-test stack, Dec 2026): when the in-app switches arrive AFTER the camera started, the
// preview used to swap in a new <video> for the zoom layer - the live camera stream stayed on the removed element.
// Now the same <video> stays mounted; only the zoom marker changes.
import { act, cleanup, render } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const clientGet = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { get: (...args: unknown[]) => clientGet(...args) } }));

import FaceCaptureStage from "./FaceCaptureStage";
import { faceSwitchStore } from "@/lib/faceApi/runtimeSwitches";

beforeEach(() => { faceSwitchStore.reset(); clientGet.mockReset(); vi.stubEnv("NEXT_PUBLIC_FACE_AUTO_ZOOM", ""); });
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("FaceCaptureStage with switches that arrive late", () => {
  it("keeps the same video element when auto-zoom turns on", async () => {
    let answer: (value: unknown) => void = () => {};
    clientGet.mockReturnValue(new Promise(resolve => { answer = resolve; }));
    const videoRef = createRef<HTMLVideoElement>();
    const { container } = render(<FaceCaptureStage videoRef={videoRef} canvasRef={createRef<HTMLCanvasElement>()} phase="detecting" />);
    const before = videoRef.current;
    expect(before).not.toBeNull();
    expect(container.querySelector("[data-face-zoom]")).toBeNull();

    await act(async () => {
      answer({ data: { data: { auto_zoom: true } } });
      await Promise.resolve();
    });

    expect(container.querySelector("[data-face-zoom='1']")).not.toBeNull();
    expect(videoRef.current).toBe(before);
    expect(before?.isConnected).toBe(true);
    expect(before?.parentElement?.dataset.faceZoom).toBe("1");
  });
});
