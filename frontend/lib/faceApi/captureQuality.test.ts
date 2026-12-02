import { describe, expect, it } from "vitest";
import { captureQualityScore, frameQualityScore, sharpnessOfBox, SHARPNESS_REFERENCE } from "./captureQuality";

function image(width: number, height: number, pixel: (x: number, y: number) => number) {
  const data = new Uint8ClampedArray(width * height * 4);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const i = (y * width + x) * 4;
      data[i] = data[i + 1] = data[i + 2] = pixel(x, y);
      data[i + 3] = 255;
    }
  }
  return { data, width, height };
}

const BOX = { x: 0, y: 0, width: 40, height: 40 };

describe("sharpnessOfBox", () => {
  it("a flat (blurred) face has no sharpness, a detailed one has plenty", () => {
    expect(sharpnessOfBox(image(40, 40, () => 128), BOX)).toBe(0);
    const checker = sharpnessOfBox(image(40, 40, (x, y) => ((x + y) % 2 ? 220 : 30)), BOX, 1);
    expect(checker).toBeGreaterThan(SHARPNESS_REFERENCE);
  });

  it("an empty box is 0, never an error", () => {
    expect(sharpnessOfBox(image(4, 4, () => 0), { x: 10, y: 10, width: 5, height: 5 })).toBe(0);
  });
});

describe("frameQualityScore", () => {
  it("is high for a clear, frontal, sharp, well-exposed face", () => {
    expect(frameQualityScore({ detectionScore: 1, frontality: 1, sharpness: 500, luminance: 128 })).toBe(1);
  });

  it("drops with blur, a turned head or bad light", () => {
    const good = frameQualityScore({ detectionScore: 0.9, frontality: 0.95, sharpness: 200, luminance: 130 });
    expect(frameQualityScore({ detectionScore: 0.9, frontality: 0.95, sharpness: 10, luminance: 130 })).toBeLessThan(good);
    expect(frameQualityScore({ detectionScore: 0.9, frontality: 0.4, sharpness: 200, luminance: 130 })).toBeLessThan(good);
    expect(frameQualityScore({ detectionScore: 0.9, frontality: 0.95, sharpness: 200, luminance: 20 })).toBeLessThan(good);
  });

  it("stays within 0-1 for any input", () => {
    for (const input of [
      { detectionScore: -5, frontality: -1, sharpness: -1, luminance: -50 },
      { detectionScore: 5, frontality: 5, sharpness: 1e9, luminance: 999 },
      { detectionScore: Number.NaN, frontality: Number.NaN, sharpness: Number.NaN, luminance: Number.NaN },
    ]) {
      const score = frameQualityScore(input);
      expect(score).toBeGreaterThanOrEqual(0);
      expect(score).toBeLessThanOrEqual(1);
    }
  });
});

describe("captureQualityScore", () => {
  it("averages the chosen frames and ignores unknown ones", () => {
    expect(captureQualityScore([0.8, 0.6, Number.NaN])).toBe(0.7);
    expect(captureQualityScore([])).toBeNull();
  });
});
