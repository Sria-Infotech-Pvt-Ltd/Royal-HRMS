import { describe, expect, it } from "vitest";
import {
  ARCFACE_112_TEMPLATE, applyAffine, fivePointsFrom68, l2Normalize, pixelsToTensor, scaledSquareCrop, similarityTransform, softmax,
  type Point,
} from "./align";

function close(a: Point, b: Point, tolerance = 1e-6) {
  expect(Math.abs(a.x - b.x)).toBeLessThan(tolerance);
  expect(Math.abs(a.y - b.y)).toBeLessThan(tolerance);
}

describe("similarityTransform", () => {
  it("recovers an exact rotation + scale + shift", () => {
    const angle = 0.3, scale = 1.7, shiftX = 12, shiftY = -5;
    const move = (p: Point): Point => ({
      x: scale * (Math.cos(angle) * p.x - Math.sin(angle) * p.y) + shiftX,
      y: scale * (Math.sin(angle) * p.x + Math.cos(angle) * p.y) + shiftY,
    });
    const source = ARCFACE_112_TEMPLATE.map(p => ({ x: p.x * 2 + 40, y: p.y * 2 + 10 }));
    const target = source.map(move);
    const m = similarityTransform(source, target);
    source.forEach((p, i) => close(applyAffine(m, p), target[i], 1e-6));
  });

  it("maps a face onto the ArcFace template (the identity when it already is the template)", () => {
    const m = similarityTransform(ARCFACE_112_TEMPLATE, ARCFACE_112_TEMPLATE);
    [1, 0, 0, 1, 0, 0].forEach((expected, i) => expect(Math.abs(m[i] - expected)).toBeLessThan(1e-9));
  });

  it("refuses degenerate input", () => {
    expect(() => similarityTransform([{ x: 1, y: 1 }, { x: 1, y: 1 }], [{ x: 0, y: 0 }, { x: 1, y: 1 }])).toThrow();
    expect(() => similarityTransform([{ x: 1, y: 1 }], [{ x: 0, y: 0 }])).toThrow();
  });
});

describe("fivePointsFrom68", () => {
  it("takes eye centres, the nose tip and the mouth corners", () => {
    const landmarks = Array.from({ length: 68 }, (_, i) => ({ x: i, y: i * 2 }));
    const [leftEye, rightEye, nose, mouthLeft, mouthRight] = fivePointsFrom68(landmarks);
    close(leftEye, { x: 38.5, y: 77 });
    close(rightEye, { x: 44.5, y: 89 });
    close(nose, { x: 30, y: 60 });
    close(mouthLeft, { x: 48, y: 96 });
    close(mouthRight, { x: 54, y: 108 });
    expect(() => fivePointsFrom68(landmarks.slice(1))).toThrow();
  });
});

describe("scaledSquareCrop", () => {
  it("enlarges around the face and stays inside the image", () => {
    expect(scaledSquareCrop({ x: 100, y: 100, width: 50, height: 60 }, 2, 640, 480)).toEqual({ x: 65, y: 70, size: 120 });
    const atEdge = scaledSquareCrop({ x: 0, y: 0, width: 100, height: 100 }, 2.7, 640, 480);
    expect(atEdge.x).toBe(0);
    expect(atEdge.y).toBe(0);
    expect(scaledSquareCrop({ x: 0, y: 0, width: 400, height: 400 }, 4, 640, 480).size).toBe(480);
  });
});

describe("pixelsToTensor", () => {
  it("writes planar channels in the requested order with mean/std", () => {
    const rgba = new Uint8ClampedArray([10, 20, 30, 255, 40, 50, 60, 255]);   // 2x1 image
    expect(Array.from(pixelsToTensor(rgba, 2, 1, "RGB", [0, 0, 0], [1, 1, 1]))).toEqual([10, 40, 20, 50, 30, 60]);
    expect(Array.from(pixelsToTensor(rgba, 2, 1, "BGR", [10, 10, 10], [2, 2, 2]))).toEqual([10, 25, 5, 20, 0, 15]);
  });
});

describe("l2Normalize and softmax", () => {
  it("normalises to unit length and refuses a zero vector", () => {
    const unit = l2Normalize([3, 4]);
    expect(unit).toEqual([0.6, 0.8]);
    expect(l2Normalize([0, 0])).toEqual([]);
  });

  it("softmax sums to one and keeps the order", () => {
    const p = softmax([1, 2, 3]);
    expect(p.reduce((a, b) => a + b, 0)).toBeCloseTo(1, 10);
    expect(p[2]).toBeGreaterThan(p[1]);
  });
});
