import { describe, expect, it } from "vitest";
import {
  isSameZoom, MAX_ZOOM, NO_ZOOM, stepZoom, TARGET_FACE_FRACTION, targetZoom, zoomTransform,
} from "./autoZoom";

const VGA = { width: 640, height: 480 };

describe("targetZoom", () => {
  it("does not zoom a face that is already big enough", () => {
    const zoom = targetZoom({ x: 170, y: 90, width: 300, height: 300 }, VGA);
    expect(zoom.scale).toBe(1);
    expect(zoom.tx).toBe(0); // no zoom = nowhere to pan
    expect(zoom.ty).toBe(0);
  });

  it("zooms a small centred face up to the target size", () => {
    const width = 100;
    const zoom = targetZoom({ x: 320 - width / 2, y: 240 - width / 2, width, height: width }, VGA);
    expect(zoom.scale).toBeCloseTo(TARGET_FACE_FRACTION / (width / 640), 5);
    expect(zoom.tx).toBeCloseTo(0, 5);
    expect(zoom.ty).toBeCloseTo(0, 5);
  });

  it("never zooms beyond the maximum", () => {
    expect(targetZoom({ x: 315, y: 235, width: 10, height: 10 }, VGA).scale).toBe(MAX_ZOOM);
  });

  it("pans towards a face on the camera's right, which shows on the LEFT of the mirrored preview", () => {
    const zoom = targetZoom({ x: 400, y: 190, width: 100, height: 100 }, VGA);
    expect(zoom.tx).toBeGreaterThan(0); // picture moves right to bring the left-hand face to the centre
  });

  it("never pans so far that an empty band shows", () => {
    const zoom = targetZoom({ x: 0, y: 0, width: 80, height: 80 }, VGA);
    const limit = 0.5 - 0.5 / zoom.scale;
    expect(Math.abs(zoom.tx)).toBeLessThanOrEqual(limit + 1e-9);
    expect(Math.abs(zoom.ty)).toBeLessThanOrEqual(limit + 1e-9);
  });

  it("accounts for a 16:9 camera cropped into the 4:3 stage", () => {
    const hd = { width: 1280, height: 720 };
    const width = 200; // 15.6% of the frame, 20.8% of what the 4:3 stage shows (under the zoom cap)
    const zoom = targetZoom({ x: 640 - width / 2, y: 360 - width / 2, width, height: width }, hd);
    expect(zoom.scale).toBeCloseTo(TARGET_FACE_FRACTION / ((width / 1280) / (0.75)), 2);
  });

  it("is no zoom before sizes are known", () => {
    expect(targetZoom({ x: 0, y: 0, width: 10, height: 10 }, { width: 0, height: 0 })).toEqual(NO_ZOOM);
  });
});

describe("stepZoom / isSameZoom", () => {
  it("moves part of the way, never overshooting", () => {
    const next = stepZoom(NO_ZOOM, { scale: 2, tx: 0.2, ty: -0.1 }, 0.25);
    expect(next).toEqual({ scale: 1.25, tx: 0.05, ty: -0.025 });
  });
  it("converges", () => {
    let state = NO_ZOOM;
    const target = { scale: 2, tx: 0.2, ty: 0.1 };
    for (let i = 0; i < 60; i += 1) state = stepZoom(state, target);
    expect(isSameZoom(state, target)).toBe(true);
  });
  it("ignores sub-pixel jitter", () => {
    expect(isSameZoom({ scale: 1.5, tx: 0.1, ty: 0.1 }, { scale: 1.501, tx: 0.101, ty: 0.099 })).toBe(true);
    expect(isSameZoom({ scale: 1.5, tx: 0.1, ty: 0.1 }, { scale: 1.6, tx: 0.1, ty: 0.1 })).toBe(false);
  });
});

describe("zoomTransform", () => {
  it("pans then scales", () => {
    expect(zoomTransform({ scale: 2, tx: 0.1, ty: -0.05 })).toBe("scale(2.000) translate(10.00%, -5.00%)");
  });
  it("is the identity for no zoom", () => {
    expect(zoomTransform(NO_ZOOM)).toBe("scale(1.000) translate(0.00%, 0.00%)");
  });
});
