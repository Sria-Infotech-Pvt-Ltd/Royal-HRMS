import { describe, expect, it } from "vitest";
import { PoseSettleTracker, POSE_SETTLE_MIN_FRONTALITY, POSE_SETTLE_TIMEOUT_MS } from "./poseSettle";
import { QUALITY_THRESHOLDS } from "./qualityGate";

const FRONTAL = 0.95;
const TURNED = 0.4;

function started(now = 0) {
  const tracker = new PoseSettleTracker();
  tracker.begin(now);
  return tracker;
}

describe("PoseSettleTracker", () => {
  it("asks for a pose a little stricter than the capture gate itself", () => {
    expect(POSE_SETTLE_MIN_FRONTALITY).toBeGreaterThan(QUALITY_THRESHOLDS.MIN_FRONTALITY);
  });

  it("settles after two consecutive frontal frames", () => {
    const tracker = started();
    expect(tracker.update(FRONTAL, 100)).toBe("waiting");
    expect(tracker.update(FRONTAL, 200)).toBe("settled");
  });

  it("a turned frame breaks the run", () => {
    const tracker = started();
    tracker.update(FRONTAL, 100);
    expect(tracker.update(TURNED, 200)).toBe("waiting");
    expect(tracker.update(FRONTAL, 300)).toBe("waiting");
    expect(tracker.update(FRONTAL, 400)).toBe("settled");
  });

  it("a frame without a face breaks the run too", () => {
    const tracker = started();
    tracker.update(FRONTAL, 100);
    expect(tracker.noFace(150)).toBe("waiting");
    expect(tracker.update(FRONTAL, 200)).toBe("waiting");
  });

  it("never blocks the flow: times out while the person stays turned", () => {
    const tracker = started(1000);
    expect(tracker.update(TURNED, 1000 + POSE_SETTLE_TIMEOUT_MS - 1)).toBe("waiting");
    expect(tracker.update(TURNED, 1000 + POSE_SETTLE_TIMEOUT_MS)).toBe("timed_out");
  });

  it("also times out when the face has left the frame", () => {
    const tracker = started(0);
    expect(tracker.noFace(POSE_SETTLE_TIMEOUT_MS)).toBe("timed_out");
  });

  it("does nothing until begun, and begin() is idempotent", () => {
    const tracker = new PoseSettleTracker();
    expect(tracker.isActive).toBe(false);
    expect(tracker.update(FRONTAL, 0)).toBe("waiting");
    expect(tracker.noFace(99_999)).toBe("waiting");
    tracker.begin(0);
    tracker.begin(5000);                       // ignored: the first start time stands
    expect(tracker.elapsedMs(700)).toBe(700);
  });

  it("reset() ends the pause", () => {
    const tracker = started();
    tracker.reset();
    expect(tracker.isActive).toBe(false);
    expect(tracker.elapsedMs(1000)).toBe(0);
  });
});
