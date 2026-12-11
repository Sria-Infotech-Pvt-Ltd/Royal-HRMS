import { describe, expect, it } from "vitest";
import { MAX_ZOOM, MIN_ZOOM, centredOffset, clampOffset, clampZoom, coverScale, sourceRect, zoomAroundCentre } from "./photoCrop";

const WIDE = { width: 1600, height: 800 };     // landscape photo
const TALL = { width: 600, height: 1200 };     // portrait photo
const BOX = 300;

describe("photoCrop", () => {
  it("covers the box with the smaller side exactly filling it", () => {
    expect(coverScale(WIDE, BOX)).toBeCloseTo(0.375);            // 800 * 0.375 = 300
    expect(coverScale(TALL, BOX)).toBeCloseTo(0.5);              // 600 * 0.5 = 300
  });

  it("starts centred, which is what the automatic crop does", () => {
    const scale = coverScale(WIDE, BOX);
    expect(centredOffset(WIDE, BOX, scale)).toEqual({ x: -150, y: 0 });            // (300 - 1600*0.375) / 2
    const portrait = centredOffset(TALL, BOX, coverScale(TALL, BOX));
    expect(portrait).toEqual({ x: 0, y: -150 });
  });

  it("never lets the photo leave an empty edge in the box", () => {
    const scale = coverScale(WIDE, BOX);
    expect(clampOffset({ x: 50, y: 50 }, WIDE, BOX, scale)).toEqual({ x: 0, y: 0 });              // dragged too far right/down
    expect(clampOffset({ x: -9999, y: -9999 }, WIDE, BOX, scale)).toEqual({ x: -300, y: 0 });     // far edge stops at the box edge
  });

  it("limits the zoom to its range and survives a bad number", () => {
    expect(clampZoom(0.2)).toBe(MIN_ZOOM);
    expect(clampZoom(99)).toBe(MAX_ZOOM);
    expect(clampZoom(Number.NaN)).toBe(MIN_ZOOM);
    expect(clampZoom(2.5)).toBe(2.5);
  });

  it("keeps the middle of the box on the same spot when zooming", () => {
    const scale = coverScale(WIDE, BOX);
    const start = centredOffset(WIDE, BOX, scale);
    const centreBefore = { x: (BOX / 2 - start.x) / scale, y: (BOX / 2 - start.y) / scale };
    const zoomed = zoomAroundCentre(start, WIDE, BOX, scale, scale * 2);
    const centreAfter = { x: (BOX / 2 - zoomed.x) / (scale * 2), y: (BOX / 2 - zoomed.y) / (scale * 2) };
    expect(centreAfter.x).toBeCloseTo(centreBefore.x);
    expect(centreAfter.y).toBeCloseTo(centreBefore.y);
  });

  it("maps the box back to a square of the original photo", () => {
    const scale = coverScale(WIDE, BOX);
    const rect = sourceRect({ x: -150, y: 0 }, BOX, scale);
    expect(rect.size).toBeCloseTo(800);                          // the full height of the photo
    expect(rect.x).toBeCloseTo(400);                             // starts 400 px in from the left: the middle 800 px
    expect(rect.y).toBeCloseTo(0);
    const zoomed = sourceRect({ x: 0, y: 0 }, BOX, scale * 2);
    expect(zoomed.size).toBeCloseTo(400);                        // zoom 2 shows half as much of the photo
  });
});
