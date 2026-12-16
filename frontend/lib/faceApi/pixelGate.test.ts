import { describe, expect, it } from "vitest";
import {
  assessPixelDistance, assessRatioDistance, capturePixelScale, interEyeDistance, isBoxClipped,
  MAX_UNCLIPPED_FACE_WIDTH_RATIO,
} from "./pixelGate";

// Six points per eye, like face-api.js's 68-point model: a ring around a centre.
function eye(cx: number, cy: number): { x: number; y: number }[] {
  return [[-6, 0], [-3, -2], [3, -2], [6, 0], [3, 2], [-3, 2]].map(([dx, dy]) => ({ x: cx + dx, y: cy + dy }));
}

describe("interEyeDistance", () => {
  it("measures between the eye centres", () => {
    expect(interEyeDistance(eye(100, 100), eye(150, 100))).toBeCloseTo(50, 5);
  });
  it("handles a tilted head (diagonal distance)", () => {
    expect(interEyeDistance(eye(0, 0), eye(30, 40))).toBeCloseTo(50, 5);
  });
  it("is 0 when a landmark group is missing", () => {
    expect(interEyeDistance([], eye(10, 10))).toBe(0);
  });
});

describe("isBoxClipped", () => {
  const frame = { width: 1000, height: 800 };
  it("is false for a face well inside the frame", () => {
    expect(isBoxClipped({ x: 300, y: 200, width: 300, height: 360 }, frame)).toBe(false);
  });
  it.each([
    ["left", { x: 2, y: 200, width: 300, height: 300 }],
    ["top", { x: 300, y: -10, width: 300, height: 300 }],
    ["right", { x: 700, y: 200, width: 299, height: 300 }],
    ["bottom", { x: 300, y: 500, width: 300, height: 299 }],
  ])("is true when the box touches the %s edge", (_edge, box) => {
    expect(isBoxClipped(box, frame)).toBe(true);
  });
  it("never blocks before the frame size is known", () => {
    expect(isBoxClipped({ x: 0, y: 0, width: 10, height: 10 }, { width: 0, height: 0 })).toBe(false);
  });
});

describe("assessPixelDistance", () => {
  const base = { iedPx: 60, faceWidthRatio: 0.3, clipped: false, minIedPx: 40 };
  it("accepts enough pixels between the eyes", () => {
    expect(assessPixelDistance(base)).toBeNull();
  });
  it("accepts exactly the floor", () => {
    expect(assessPixelDistance({ ...base, iedPx: 40 })).toBeNull();
  });
  it("calls too few pixels too far", () => {
    expect(assessPixelDistance({ ...base, iedPx: 39.9 })).toBe("too_far");
  });
  it("accepts a small share of the frame when the pixels are there (the point of the change)", () => {
    expect(assessPixelDistance({ ...base, faceWidthRatio: 0.1, iedPx: 45 })).toBeNull();
    expect(assessRatioDistance(0.1)).toBe("too_far");
  });
  it("calls a cut-off face too close, even with plenty of pixels", () => {
    expect(assessPixelDistance({ ...base, clipped: true })).toBe("too_close");
  });
  it("calls a face filling the frame too close", () => {
    expect(assessPixelDistance({ ...base, faceWidthRatio: MAX_UNCLIPPED_FACE_WIDTH_RATIO + 0.01 })).toBe("too_close");
  });
  it("refuses a non-finite measurement as too far", () => {
    expect(assessPixelDistance({ ...base, iedPx: Number.NaN })).toBe("too_far");
  });
});

describe("assessRatioDistance (the original rule, unchanged)", () => {
  it.each([[0.19, "too_far"], [0.2, null], [0.75, null], [0.76, "too_close"]])("%s -> %s", (ratio, code) => {
    expect(assessRatioDistance(ratio)).toBe(code);
  });
});

describe("capturePixelScale", () => {
  it("is 1 for a camera no wider than the capture frame", () => {
    expect(capturePixelScale(640, 800, false)).toBe(1);
  });
  it("shrinks a 1280-wide preview to the 800-wide capture frame", () => {
    expect(capturePixelScale(1280, 800, false)).toBeCloseTo(0.625, 5);
  });
  it("is 1 with the full-resolution crop on", () => {
    expect(capturePixelScale(1280, 800, true)).toBe(1);
  });
  it("is 1 before the video size is known", () => {
    expect(capturePixelScale(0, 800, false)).toBe(1);
  });
});
