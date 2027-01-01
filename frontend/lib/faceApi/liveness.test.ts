import { describe, expect, it } from "vitest";
import type { FaceLandmarks68 } from "face-api.js";
import { LivenessTracker } from "./liveness";

// Synthetic 68-point landmarks - only the three groups the tracker reads (both eyes and the nose).
// Eye: 30px wide, `lid` px between the upper and lower lid -> EAR = lid / 30 (0.30 open, ~0.07 closed).
// Eyes span x 100-200 (inter-eye width 100px), so a nose shift of 12px is a head-turn ratio of 0.12.
type Pt = { x: number; y: number };
function eye(x0: number, lid: number): Pt[] {
  const w = 30, y = 100;
  return [
    { x: x0, y },                     { x: x0 + w * 0.33, y: y - lid / 2 }, { x: x0 + w * 0.66, y: y - lid / 2 },
    { x: x0 + w, y },                 { x: x0 + w * 0.66, y: y + lid / 2 }, { x: x0 + w * 0.33, y: y + lid / 2 },
  ];
}
function frame(lid: number, noseX: number): FaceLandmarks68 {
  const nose: Pt[] = Array.from({ length: 9 }, (_, i) => ({ x: noseX, y: 120 + i }));
  const mouth: Pt[] = [{ x: CENTRE - 20, y: 170 }, { x: CENTRE + 20, y: 170 }];
  return {
    getLeftEye: () => eye(100, lid),
    getRightEye: () => eye(170, lid),
    getNose: () => nose,
    getMouth: () => mouth,
  } as unknown as FaceLandmarks68;
}

const OPEN = 9, CLOSED = 2, CENTRE = 150;

function feed(tracker: LivenessTracker, frames: Array<[number, number]>) {
  for (const [lid, noseX] of frames) tracker.addSample(frame(lid, noseX));
}
/** Several steady frames so the open-eye and nose baselines exist. */
function settle(tracker: LivenessTracker, n = 12) {
  feed(tracker, Array.from({ length: n }, () => [OPEN, CENTRE] as [number, number]));
}
/** A genuine blink: eyes close for a few frames, then reopen. */
function blink(tracker: LivenessTracker) {
  feed(tracker, [[CLOSED, CENTRE], [CLOSED, CENTRE], [CLOSED, CENTRE], [OPEN, CENTRE], [OPEN, CENTRE]]);
}
/** A genuine head turn: the nose moves 20px sideways (ratio 0.20 > 0.10) for a few frames, then back. */
function turn(tracker: LivenessTracker) {
  feed(tracker, [[OPEN, CENTRE + 10], [OPEN, CENTRE + 20], [OPEN, CENTRE + 20], [OPEN, CENTRE + 10], [OPEN, CENTRE]]);
}

describe("blink_and_turn (kept for callers that need it; no screen since Dec 2026): BOTH signals are required", () => {
  it("does not pass on a head turn alone", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t); turn(t);
    expect(t.getResult().passed).toBe(false);
    expect(t.getProgress()).toEqual({ blink: false, turn: true });
  });

  it("does not pass on a blink alone", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t); blink(t);
    expect(t.getResult().passed).toBe(false);
    expect(t.getProgress()).toEqual({ blink: true, turn: false });
  });

  it("passes once both a blink and a head turn have been seen, in either order", () => {
    const a = new LivenessTracker("blink_and_turn");
    settle(a); blink(a); turn(a);
    expect(a.getResult()).toMatchObject({ passed: true, signal: "blink_and_head_turn" });

    const b = new LivenessTracker("blink_and_turn");
    settle(b); turn(b); blink(b);
    expect(b.getResult()).toMatchObject({ passed: true, signal: "blink_and_head_turn" });
  });

  it("is the default mode", () => {
    const t = new LivenessTracker();
    settle(t); turn(t);
    expect(t.getResult().passed).toBe(false);
  });

  it("head-turn landmarks without a blink never pass", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t, 20);
    feed(t, Array.from({ length: 30 }, (_, i) => [OPEN, CENTRE + (i % 4 < 2 ? 18 : -18)] as [number, number]));
    expect(t.getProgress().turn).toBe(true);
    expect(t.getResult().passed).toBe(false);
  });
});

describe("turn_only (Punch In / Punch Out)", () => {
  it("passes on a head turn alone", () => {
    const t = new LivenessTracker("turn_only");
    settle(t); turn(t);
    expect(t.getResult()).toMatchObject({ passed: true, signal: "head_turn" });
  });

  it("does not pass on a blink alone", () => {
    const t = new LivenessTracker("turn_only");
    settle(t); blink(t);
    expect(t.getResult().passed).toBe(false);
  });

  it("does not pass with no movement at all", () => {
    const t = new LivenessTracker("turn_only");
    settle(t, 40);
    expect(t.getResult()).toMatchObject({ passed: false, signal: null });
  });

  it("can be switched mode on the fly (setMode)", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t); turn(t);
    expect(t.getResult().passed).toBe(false);
    t.setMode("turn_only");
    expect(t.getResult().passed).toBe(true);
  });
});

describe("a flat photo is not a head turn", () => {
  type Map2D = (p: Pt) => Pt;
  /** The steady face as a photo moved by `map`: every landmark goes with it, as on paper. */
  function photo(map: Map2D, noseX = CENTRE): FaceLandmarks68 {
    const face = frame(OPEN, noseX);
    const moved = (points: Pt[]) => points.map(map);
    return {
      getLeftEye: () => moved(face.getLeftEye()), getRightEye: () => moved(face.getRightEye()),
      getNose: () => moved(face.getNose()), getMouth: () => moved(face.getMouth()),
    } as unknown as FaceLandmarks68;
  }
  const slide = (dx: number, dy = 0): Map2D => p => ({ x: p.x + dx, y: p.y + dy });
  const rotate = (degrees: number): Map2D => p => {
    const a = (degrees * Math.PI) / 180;
    return { x: p.x * Math.cos(a) - p.y * Math.sin(a), y: p.x * Math.sin(a) + p.y * Math.cos(a) };
  };
  const scale = (sx: number, sy = sx): Map2D => p => ({ x: p.x * sx, y: p.y * sy });

  it.each<[string, Map2D]>([
    ["slid right", slide(60)], ["slid left", slide(-60)], ["moved up", slide(0, -40)], ["tilted", rotate(20)],
    ["tilted the other way", rotate(-20)], ["brought closer", scale(1.4)], ["moved away", scale(0.7)], ["angled", scale(0.8, 1)],
  ])("%s: never passes", (_name, map) => {
    const t = new LivenessTracker("turn_only");
    settle(t);
    for (let i = 0; i < 10; i++) t.addSample(photo(map));
    expect(t.getProgress().turn).toBe(false);
  });

  it("a steeply angled photo does not pass even when its nose seems to move: it has become too narrow", () => {
    const t = new LivenessTracker("turn_only");
    settle(t);
    for (let i = 0; i < 5; i++) t.addSample(photo(scale(0.7, 1), CENTRE + 20));
    expect(t.getProgress().turn).toBe(false);
  });

  it("a real turn still counts while the person moves, leans in or tilts their head", () => {
    for (const map of [slide(-60), scale(1.3), rotate(15)]) {
      const t = new LivenessTracker("turn_only");
      settle(t);
      t.addSample(photo(map, CENTRE + 20));
      expect(t.getProgress().turn).toBe(false); // one frame alone could be noise
      t.addSample(photo(map, CENTRE + 20));
      expect(t.getProgress().turn).toBe(true);
    }
  });
});

describe("noise robustness", () => {
  it("one over-wide eye frame does not inflate the open-eye baseline into a false blink", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t, 20);
    feed(t, [[40, CENTRE]]); // a single spurious, much-too-open reading
    settle(t, 20);           // ordinary open eyes afterwards
    expect(t.getProgress().blink).toBe(false);
  });

  it("a real blink is still detected after such a spike", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t, 20);
    feed(t, [[40, CENTRE]]);
    settle(t, 20);
    blink(t);
    expect(t.getProgress().blink).toBe(true);
  });

  it("the head-turn baseline is the median of the first frames, so one off-centre first frame does not matter", () => {
    const t = new LivenessTracker("turn_only");
    feed(t, [[OPEN, CENTRE + 15], [OPEN, CENTRE], [OPEN, CENTRE], [OPEN, CENTRE], [OPEN, CENTRE]]);
    feed(t, Array.from({ length: 20 }, () => [OPEN, CENTRE] as [number, number]));
    expect(t.getProgress().turn).toBe(false);
  });
});

describe("reset", () => {
  it("clears every observed signal", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t); blink(t); turn(t);
    expect(t.getResult().passed).toBe(true);
    t.reset();
    expect(t.getProgress()).toEqual({ blink: false, turn: false });
    expect(t.getResult().passed).toBe(false);
  });

  it("scores stay within 0..1", () => {
    const t = new LivenessTracker("blink_and_turn");
    settle(t); blink(t); turn(t);
    const { score } = t.getResult();
    expect(score).toBeGreaterThanOrEqual(0);
    expect(score).toBeLessThanOrEqual(1);
  });
});

describe("directed head turn (punch challenge)", () => {
  // The frames are raw camera frames: the nose moving towards the frame's right (+x) is the person turning to THEIR left.
  function turnTowardsFrameRight(tracker: LivenessTracker) { turn(tracker); }
  function turnTowardsFrameLeft(tracker: LivenessTracker) {
    feed(tracker, [[OPEN, CENTRE - 10], [OPEN, CENTRE - 20], [OPEN, CENTRE - 20], [OPEN, CENTRE - 10], [OPEN, CENTRE]]);
  }

  it("asked for 'left': a turn to the person's left passes", () => {
    const t = new LivenessTracker("turn_only");
    t.setRequiredDirection("left");
    settle(t); turnTowardsFrameRight(t);
    expect(t.getResult().passed).toBe(true);
  });

  it("asked for 'left': a turn the other way never passes, and is reported for guidance", () => {
    const t = new LivenessTracker("turn_only");
    t.setRequiredDirection("left");
    settle(t); turnTowardsFrameLeft(t);
    expect(t.getResult().passed).toBe(false);
    expect(t.turnedTheWrongWay).toBe(true);
  });

  it("asked for 'right': only the person's right counts", () => {
    const t = new LivenessTracker("turn_only");
    t.setRequiredDirection("right");
    settle(t); turnTowardsFrameRight(t);
    expect(t.getResult().passed).toBe(false);
    turnTowardsFrameLeft(t);
    expect(t.getResult().passed).toBe(true);
    expect(t.turnedTheWrongWay).toBe(false);
  });

  it("no direction set: either way counts, as before", () => {
    const t = new LivenessTracker("turn_only");
    settle(t); turnTowardsFrameLeft(t);
    expect(t.getResult().passed).toBe(true);
  });

  it("changing the required direction restarts the turn check", () => {
    const t = new LivenessTracker("turn_only");
    settle(t); turnTowardsFrameRight(t);
    expect(t.getResult().passed).toBe(true);
    t.setRequiredDirection("right");
    expect(t.getResult().passed).toBe(false);
  });
});
