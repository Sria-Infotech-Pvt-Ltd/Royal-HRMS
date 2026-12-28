import { describe, expect, it } from "vitest";
import {
  CROP_MAX_ZOOM, PHOTO_MAX_BYTES, PHOTO_MIN_BYTES, clampCrop, cropRect, fitPhoto, initialCrop, zoomCrop,
  type PhotoEncoder,
} from "./photoFit";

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

describe("crop (Profile Photo modal)", () => {
  const V = 260;

  it("starts centred at zoom 1, covering the frame: a landscape photo crops its centre square", () => {
    const c = initialCrop(1200, 800, V);
    expect(c.zoom).toBe(1);
    expect(c.y).toBe(0);
    const r = cropRect(1200, 800, V, c);
    expect(r.sw).toBeCloseTo(800);
    expect(r.sh).toBeCloseTo(800);
    expect(r.sx).toBeCloseTo(200);
    expect(r.sy).toBeCloseTo(0);
  });

  it("dragging can never uncover the frame (photo always fills it)", () => {
    const far = clampCrop(1200, 800, V, { zoom: 1, x: 5000, y: -5000 });
    const r = cropRect(1200, 800, V, far);
    expect(r.sx).toBeCloseTo(0);
    expect(r.sy).toBeCloseTo(0);
    const other = cropRect(1200, 800, V, clampCrop(1200, 800, V, { zoom: 1, x: -5000, y: 0 }));
    expect(other.sx + other.sw).toBeCloseTo(1200);
  });

  it("zooming in selects a smaller region around the frame centre, within the zoom limits", () => {
    const start = initialCrop(800, 800, V);
    const z2 = zoomCrop(800, 800, V, start, 2);
    const r = cropRect(800, 800, V, z2);
    expect(r.sw).toBeCloseTo(400);
    expect(r.sx).toBeCloseTo(200);
    expect(r.sy).toBeCloseTo(200);
    expect(zoomCrop(800, 800, V, start, 99).zoom).toBe(CROP_MAX_ZOOM);
    expect(zoomCrop(800, 800, V, z2, 0.1).zoom).toBe(1);
  });

  it("the cropped region always stays inside the photo", () => {
    const c = zoomCrop(640, 480, V, initialCrop(640, 480, V), 3, 0, 0);
    const r = cropRect(640, 480, V, clampCrop(640, 480, V, { ...c, x: 10, y: 10 }));
    expect(r.sx).toBeGreaterThanOrEqual(0);
    expect(r.sy).toBeGreaterThanOrEqual(0);
    expect(r.sx + r.sw).toBeLessThanOrEqual(640 + 1e-9);
    expect(r.sy + r.sh).toBeLessThanOrEqual(480 + 1e-9);
  });

  it("a small cropped photo is sized up into the accepted range, like a camera capture", async () => {
    const { encode } = fake(30 * KB);                          // e.g. a 19 KB WhatsApp image
    const blob = await fitPhoto(encode);
    expect(blob!.size).toBeGreaterThanOrEqual(PHOTO_MIN_BYTES);
    expect(blob!.size).toBeLessThanOrEqual(PHOTO_MAX_BYTES);
  });
});
