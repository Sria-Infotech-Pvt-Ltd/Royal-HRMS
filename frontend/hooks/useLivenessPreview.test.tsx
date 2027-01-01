// @vitest-environment jsdom
// The hand-over from framing to the head-turn check: the steady, frontal frames ARE the "looking straight" baseline, so a
// person who turns as soon as the prompt appears passes at once instead of running the check out of time.
import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const queue: unknown[] = [];
vi.mock("@/lib/faceApi/loadModels", () => {
  class TinyFaceDetectorOptions { constructor(public options: unknown) {} }
  return { faceapi: {
    TinyFaceDetectorOptions,
    detectSingleFace: () => ({ withFaceLandmarks: () => Promise.resolve(queue.shift()) }),
  } };
});
vi.mock("@/lib/faceApi/overlay", () => ({
  syncCanvasSize: vi.fn(), drawDetectionBox: vi.fn(), clearOverlay: vi.fn(), OVERLAY_COLOR: {},
}));
vi.mock("@/lib/faceApi/frameCapture", () => ({ sampleFaceAndFrameLuminance: () => ({ face: 120, frame: 120 }) }));

import { useLivenessPreview, type PreviewRefs } from "./useLivenessPreview";
import { LivenessTracker } from "@/lib/faceApi/liveness";
import { PoseSettleTracker } from "@/lib/faceApi/poseSettle";
import { STABLE_FRAMES_TO_START_LIVENESS, VERIFY_STABLE_FRAMES, type CaptureContext } from "@/lib/faceApi/livenessCaptureConfig";

type Point = { x: number; y: number };

/** A well-framed face whose nose is `turn` px off centre (eyes 100 px wide: 12 px and more is a head turn). */
function face(turn = 0) {
  const eye = (x0: number): Point[] => [0, 10, 20, 30, 20, 10].map((dx, i) => ({ x: x0 + dx, y: 220 + (i === 1 || i === 2 ? -4 : i > 3 ? 4 : 0) }));
  const nose: Point[] = Array.from({ length: 9 }, (_, i) => ({ x: 320 + turn, y: 230 + i * 5 }));
  return {
    detection: { score: 0.95, box: { x: 210, y: 120, width: 220, height: 260 } },
    landmarks: { getLeftEye: () => eye(270), getRightEye: () => eye(340), getNose: () => nose,
      getMouth: () => [{ x: 300, y: 300 }, { x: 340, y: 300 }] },
  };
}

function setup(purpose: "verify" | "register" = "verify") {
  const ref = <T,>(current: T) => ({ current });
  const telemetry = new Proxy({}, { get: () => () => undefined });
  const phaseRef = ref("detecting");
  const tracker = new LivenessTracker("turn_only", purpose === "verify" ? VERIFY_STABLE_FRAMES : undefined);
  const context = {
    videoRef: ref({ readyState: 4, videoWidth: 640, videoHeight: 480, parentElement: null }), canvasRef: ref({}), rafRef: ref(null),
    telemetryRef: ref(telemetry), phaseRef, livenessTrackerRef: ref(tracker),
    setPhase: (phase: string) => { phaseRef.current = phase; },
  } as unknown as CaptureContext; // only the members the preview loop reads
  const refs = {
    stableFrameCountRef: ref(0), steadyFramesRef: ref([]), livenessStartRef: ref(0), livenessFramesRef: ref({ total: 0, withFace: 0 }),
    livenessScoreRef: ref(0), poseSettleRef: ref(new PoseSettleTracker()), progressRef: ref({ blink: false, turn: false }),
    lowLightFramesRef: ref(0), lowLightLatchedRef: ref(false), lumaRef: ref(null), frameTickRef: ref(0),
    sampleCanvasRef: ref(null), fpsTimesRef: ref([]), liveOptionsRef: ref({}),
  } as unknown as PreviewRefs;
  const deps = {
    captureAndFinish: vi.fn(async () => undefined), showHint: vi.fn(), resetProgress: vi.fn(), maybeBoostCamera: vi.fn(),
    ensureTurnChallenge: vi.fn(), turnDirectionRef: ref(null), setLowLight: vi.fn(), setLivenessProgress: vi.fn(), purpose,
  };
  const { result } = renderHook(() => useLivenessPreview(context, refs, deps));
  return { run: result.current, tracker, phaseRef, deps };
}

describe("useLivenessPreview: framing to head turn", () => {
  beforeEach(() => {
    queue.length = 0;
    // Stops by itself once the scripted frames run out.
    vi.stubGlobal("requestAnimationFrame", (callback: () => void) => { if (queue.length) setTimeout(callback, 0); return 1; });
  });

  it("a turn made straight after the prompt counts at once", async () => {
    for (let i = 0; i < VERIFY_STABLE_FRAMES; i++) queue.push(face());
    queue.push(face(20), face(20));
    const { run, tracker, phaseRef } = setup();
    run();
    await waitFor(() => expect(tracker.getProgress().turn).toBe(true));
    expect(phaseRef.current).toBe("liveness_checking");
  });

  it("a punch starts taking pictures as soon as the turn is seen; registration waits for a straight face", async () => {
    const script = () => {
      queue.length = 0;
      for (let i = 0; i < STABLE_FRAMES_TO_START_LIVENESS; i++) queue.push(face());
      queue.push(face(20), face(20));
    };
    script();
    const punch = setup("verify");
    punch.run();
    await waitFor(() => expect(punch.deps.captureAndFinish).toHaveBeenCalledTimes(1));

    script();
    const registration = setup("register");
    registration.run();
    await waitFor(() => expect(registration.tracker.getProgress().turn).toBe(true));
    await waitFor(() => expect(registration.deps.showHint).toHaveBeenCalledWith("look_straight", expect.any(String)));
    expect(registration.deps.captureAndFinish).not.toHaveBeenCalled();
  });

  it("standing still never passes: the baseline alone is not a turn", async () => {
    for (let i = 0; i < STABLE_FRAMES_TO_START_LIVENESS + 6; i++) queue.push(face());
    const { run, tracker, phaseRef } = setup();
    run();
    await waitFor(() => expect(queue).toHaveLength(0));
    await waitFor(() => expect(phaseRef.current).toBe("liveness_checking"));
    expect(tracker.getProgress().turn).toBe(false);
  });
});
