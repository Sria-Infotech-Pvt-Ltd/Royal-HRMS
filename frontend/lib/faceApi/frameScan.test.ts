// @vitest-environment jsdom
// scanQualityGatedFrame with a fake detector and fake canvases (plan Phase 1A/1B): the distance numbers, the
// full-resolution crop pass (used / fallback), the pixel rule, and that the original single pass is unchanged.
import { beforeEach, describe, expect, it, vi } from "vitest";

const detectAllFaces = vi.fn();
vi.mock("@/lib/faceApi/loadModels", () => ({
  faceapi: { detectAllFaces: (...args: unknown[]) => detectAllFaces(...args) },
}));

import { scanQualityGatedFrame, type FrameScanOptions, type RoiCanvases } from "./frameScan";

type Pt = { x: number; y: number };

/** A detected face whose eyes sit `ied` apart around (cx, cy), with a frontal nose. */
function face(cx: number, cy: number, boxWidth: number, ied: number, score = 0.95) {
  const eye = (ex: number, ey: number): Pt[] =>
    [[-4, 0], [-2, -1], [2, -1], [4, 0], [2, 1], [-2, 1]].map(([dx, dy]) => ({ x: ex + dx, y: ey + dy }));
  const leftEye = eye(cx - ied / 2, cy);
  const rightEye = eye(cx + ied / 2, cy);
  const nose: Pt[] = [0, 1, 2, 3].map(i => ({ x: cx, y: cy + 10 + i * 5 }));
  return {
    detection: { score, box: { x: cx - boxWidth / 2, y: cy - boxWidth / 2, width: boxWidth, height: boxWidth * 1.1 } },
    landmarks: { getLeftEye: () => leftEye, getRightEye: () => rightEye, getNose: () => nose, positions: [] },
  };
}

function detectorReturns(...perCall: unknown[][]) {
  perCall.forEach(results => {
    detectAllFaces.mockImplementationOnce(() => ({ withFaceLandmarks: () => Promise.resolve(results) }));
  });
}

/** A canvas stand-in: width/height plus a 2D context whose pixels are a uniform, well-lit grey. */
function fakeCanvas(): HTMLCanvasElement {
  const canvas = {
    width: 0, height: 0,
    getContext: () => ({
      drawImage: vi.fn(),
      putImageData: vi.fn(),
      getImageData: (_x: number, _y: number, w: number, h: number) =>
        ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4).fill(150) }),
    }),
  };
  return canvas as unknown as HTMLCanvasElement; // only the members the scan uses exist
}

function video(width: number, height: number): HTMLVideoElement {
  return { videoWidth: width, videoHeight: height } as unknown as HTMLVideoElement; // only the size is read
}

const options = (extra: Partial<FrameScanOptions> = {}): FrameScanOptions => ({
  normalizeLighting: false, minDetectionScore: 0.8, maxFrameWidth: 800,
  detectorOptions: {} as FrameScanOptions["detectorOptions"], // the detector is mocked
  minIedPx: 40, pixelGate: false, ...extra,
});

beforeEach(() => {
  detectAllFaces.mockReset();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null); // snapshot() copies onto a real canvas
});

describe("scanQualityGatedFrame - original single pass", () => {
  it("judges the reduced frame and measures the eye distance", async () => {
    detectorReturns([face(320, 240, 200, 80)]);
    const result = await scanQualityGatedFrame(video(640, 480), fakeCanvas(), options());
    expect(detectAllFaces).toHaveBeenCalledTimes(1);
    expect(result.frame).not.toBeNull();
    expect(result.roi).toBeUndefined();
    expect(result.distanceSample).toMatchObject({ boxWidthPx: 200, ratioCode: null, pixelCode: null });
    expect(result.distanceSample?.iedPx).toBeCloseTo(80, 5);
  });

  it("keeps refusing a small share of the frame while the pixel rule is off", async () => {
    detectorReturns([face(320, 240, 100, 45)]); // 100/640 = 15.6% of the frame
    const result = await scanQualityGatedFrame(video(640, 480), fakeCanvas(), options());
    expect(result.frame).toBeNull();
    expect(result.codes).toContain("too_far");
    expect(result.distanceSample).toMatchObject({ ratioCode: "too_far", pixelCode: null }); // telemetry: "rescued"
  });

  it("returns nothing (no throw) while the video has no size yet", async () => {
    const result = await scanQualityGatedFrame(video(0, 0), fakeCanvas(), options());
    expect(result.frame).toBeNull();
    expect(detectAllFaces).not.toHaveBeenCalled();
  });

  it("refuses two faces", async () => {
    detectorReturns([face(200, 240, 150, 60), face(450, 240, 150, 60)]);
    const result = await scanQualityGatedFrame(video(640, 480), fakeCanvas(), options());
    expect(result.codes).toEqual(["multiple_faces"]);
  });
});

describe("scanQualityGatedFrame - pixel rule on (plan Phase 1C)", () => {
  it("accepts a small share of the frame with enough pixels between the eyes", async () => {
    detectorReturns([face(320, 240, 100, 45)]);
    const result = await scanQualityGatedFrame(video(640, 480), fakeCanvas(), options({ pixelGate: true }));
    expect(result.frame).not.toBeNull();
    expect(result.codes).toEqual([]);
  });

  it("refuses too few pixels between the eyes", async () => {
    detectorReturns([face(320, 240, 100, 30)]);
    const result = await scanQualityGatedFrame(video(640, 480), fakeCanvas(), options({ pixelGate: true }));
    expect(result.codes).toContain("too_far");
  });

  it("refuses a cut-off face as too close", async () => {
    detectorReturns([face(40, 240, 120, 60)]); // box starts at x = -20
    const result = await scanQualityGatedFrame(video(640, 480), fakeCanvas(), options({ pixelGate: true }));
    expect(result.codes).toContain("too_close");
  });
});

describe("scanQualityGatedFrame - full-resolution crop (plan Phase 1B)", () => {
  const canvases = (): RoiCanvases => ({ native: fakeCanvas(), crop: fakeCanvas() });

  it("finds the face again on the crop and judges it there", async () => {
    // 1280x720 camera reduced to 800x450: the face is 60 px wide there; on the native crop its eyes are 50 px apart.
    detectorReturns([face(400, 225, 60, 25)], [face(150, 150, 120, 50)]);
    const roiCanvases = canvases();
    const result = await scanQualityGatedFrame(video(1280, 720), fakeCanvas(), options({ roiCanvases, pixelGate: true }));
    expect(detectAllFaces).toHaveBeenCalledTimes(2);
    expect(detectAllFaces.mock.calls[1][0]).toBe(roiCanvases.crop);
    expect(result.roi).toBe("used");
    expect(result.frame).not.toBeNull();
    expect(result.distanceSample?.iedPx).toBeCloseTo(50, 5);
    // Whole-frame facts still come from the reduced frame: 60/800 is far under the old 20% rule.
    expect(result.distanceSample?.ratioCode).toBe("too_far");
    expect(roiCanvases.native.width).toBe(1280);
    expect(roiCanvases.crop.width).toBe(roiCanvases.crop.height);
  });

  it("falls back to the reduced frame when the crop holds no single face", async () => {
    detectorReturns([face(400, 225, 200, 80)], []);
    const result = await scanQualityGatedFrame(video(1280, 720), fakeCanvas(), options({ roiCanvases: canvases() }));
    expect(result.roi).toBe("fallback");
    expect(result.distanceSample?.iedPx).toBeCloseTo(80, 5);
  });

  it("never runs the crop pass when the reduced frame has two faces", async () => {
    detectorReturns([face(200, 225, 150, 60), face(600, 225, 150, 60)]);
    const result = await scanQualityGatedFrame(video(1280, 720), fakeCanvas(), options({ roiCanvases: canvases() }));
    expect(detectAllFaces).toHaveBeenCalledTimes(1);
    expect(result.codes).toEqual(["multiple_faces"]);
  });

  it("skips the crop pass for a face too small to crop", async () => {
    detectorReturns([face(400, 225, 10, 4)]); // 16 px wide natively: the grown crop is under ROI_MIN_SIDE
    const result = await scanQualityGatedFrame(video(1280, 720), fakeCanvas(), options({ roiCanvases: canvases() }));
    expect(detectAllFaces).toHaveBeenCalledTimes(1);
    expect(result.roi).toBe("fallback");
  });
});
