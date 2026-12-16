import { describe, expect, it } from "vitest";
import { ROI_MARGIN, ROI_MAX_SIDE, ROI_MIN_SIDE, roiOutputSize, roiRect, scaleBox } from "./roiCrop";

const HD = { width: 1280, height: 720 };

describe("scaleBox", () => {
  it("scales every side", () => {
    expect(scaleBox({ x: 10, y: 20, width: 30, height: 40 }, 1.6)).toEqual({ x: 16, y: 32, width: 48, height: 64 });
  });
});

describe("roiRect", () => {
  it("is a square centred on the face, grown by the margin", () => {
    const rect = roiRect({ x: 600, y: 300, width: 100, height: 120 }, HD);
    const side = Math.round(120 * (1 + 2 * ROI_MARGIN));
    expect(rect).toEqual({ x: Math.round(650 - side / 2), y: Math.round(360 - side / 2), width: side, height: side });
  });

  it("always contains the whole face box", () => {
    const box = { x: 900, y: 100, width: 150, height: 180 };
    const rect = roiRect(box, HD);
    expect(rect).not.toBeNull();
    if (!rect) return;
    expect(rect.x).toBeLessThanOrEqual(box.x);
    expect(rect.y).toBeLessThanOrEqual(box.y);
    expect(rect.x + rect.width).toBeGreaterThanOrEqual(box.x + box.width);
    expect(rect.y + rect.height).toBeGreaterThanOrEqual(box.y + box.height);
  });

  it.each([
    ["left", { x: 0, y: 300, width: 100, height: 100 }],
    ["right", { x: 1200, y: 300, width: 80, height: 80 }],
    ["top", { x: 600, y: 0, width: 100, height: 100 }],
    ["bottom", { x: 600, y: 650, width: 70, height: 70 }],
  ])("stays inside the frame near the %s edge", (_edge, box) => {
    const rect = roiRect(box, HD);
    expect(rect).not.toBeNull();
    if (!rect) return;
    expect(rect.x).toBeGreaterThanOrEqual(0);
    expect(rect.y).toBeGreaterThanOrEqual(0);
    expect(rect.x + rect.width).toBeLessThanOrEqual(HD.width);
    expect(rect.y + rect.height).toBeLessThanOrEqual(HD.height);
  });

  it("never exceeds the frame's shorter side for a huge face", () => {
    const rect = roiRect({ x: 200, y: 0, width: 700, height: 720 }, HD);
    expect(rect?.width).toBe(720);
    expect(rect?.height).toBe(720);
  });

  it("is null for a face too small to be worth a second pass", () => {
    const tiny = (ROI_MIN_SIDE / (1 + 2 * ROI_MARGIN)) - 2;
    expect(roiRect({ x: 600, y: 300, width: tiny, height: tiny }, HD)).toBeNull();
  });

  it("is null before the frame or box size is known", () => {
    expect(roiRect({ x: 0, y: 0, width: 100, height: 100 }, { width: 0, height: 0 })).toBeNull();
    expect(roiRect({ x: 0, y: 0, width: 0, height: 100 }, HD)).toBeNull();
  });

  it("uses whole pixels", () => {
    const rect = roiRect({ x: 600.4, y: 300.7, width: 99.3, height: 101.9 }, HD);
    expect(rect && [rect.x, rect.y, rect.width, rect.height].every(Number.isInteger)).toBe(true);
  });
});

describe("roiOutputSize", () => {
  it("keeps a small crop at its own size (never upscales)", () => {
    expect(roiOutputSize({ x: 0, y: 0, width: 300, height: 300 })).toEqual({ width: 300, height: 300 });
  });
  it("scales a large crop down to the maximum side", () => {
    expect(roiOutputSize({ x: 0, y: 0, width: 720, height: 720 })).toEqual({ width: ROI_MAX_SIDE, height: ROI_MAX_SIDE });
  });
});
