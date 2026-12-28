import { describe, expect, it } from "vitest";
import { PHOTO_MAX_BYTES, PHOTO_MIN_BYTES, PHOTO_TARGET_BYTES, fitPhoto, needsRefit, type PhotoEncoder } from "./photoFit";

const KB = 1024;
// A fake encoder whose size grows with resolution² and quality, like JPEG.
const fake = (bytesPerMegapixelAtQ1: number): { encode: PhotoEncoder; calls: [number, number][] } => {
  const calls: [number, number][] = [];
  return {
    calls,
    encode: async (dim, q) => {
      calls.push([dim, q]);
      return new Blob([new Uint8Array(Math.round((dim * dim) / 1e6 * bytesPerMegapixelAtQ1 * q))]);
    },
  };
};

describe("fitPhoto", () => {
  it("shrinks a large photo to the ~250 KB target, never above 1 MB", async () => {
    const { encode } = fake(900 * KB);       // a detailed phone photo
    const blob = await fitPhoto(encode);
    expect(blob).not.toBeNull();
    expect(blob!.size).toBeGreaterThanOrEqual(PHOTO_MIN_BYTES);
    expect(blob!.size).toBeLessThanOrEqual(250 * KB);
  });

  it("enlarges a small webcam frame until it reaches the 100 KB minimum", async () => {
    const { encode, calls } = fake(25 * KB);  // a low-detail webcam frame
    const blob = await fitPhoto(encode);
    expect(blob!.size).toBeGreaterThanOrEqual(PHOTO_MIN_BYTES);
    expect(blob!.size).toBeLessThanOrEqual(PHOTO_MAX_BYTES);
    expect(Math.max(...calls.map(c => c[0]))).toBeGreaterThan(1280);
  });

  it("returns null when no encoding fits the accepted range", async () => {
    const { encode } = fake(1);                // practically empty image
    expect(await fitPhoto(encode)).toBeNull();
  });
});

describe("needsRefit (Upload from Device)", () => {
  it("re-saves photos under the 100 KB minimum, like a camera capture, and large ones", () => {
    expect(needsRefit(19 * KB)).toBe(true);                    // e.g. a WhatsApp image: enlarged
    expect(needsRefit(PHOTO_MIN_BYTES - 1)).toBe(true);
    expect(needsRefit(PHOTO_TARGET_BYTES + 1)).toBe(true);     // phone photo: shrunk
  });
  it("sends photos already inside 100 KB – ~250 KB unchanged", () => {
    expect(needsRefit(PHOTO_MIN_BYTES)).toBe(false);
    expect(needsRefit(180 * KB)).toBe(false);
    expect(needsRefit(PHOTO_TARGET_BYTES)).toBe(false);
  });
  it("a small uploaded photo goes through the same search as a camera capture and ends up in range", async () => {
    const { encode } = fake(30 * KB);                          // a 19 KB-type, low-detail image
    const blob = await fitPhoto(encode);
    expect(blob!.size).toBeGreaterThanOrEqual(PHOTO_MIN_BYTES);
    expect(blob!.size).toBeLessThanOrEqual(PHOTO_MAX_BYTES);
  });
});
