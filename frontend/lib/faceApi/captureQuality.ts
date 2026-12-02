// A 0-1 quality score for a captured face frame, in the spirit of ISO/IEC 29794-5 / OFIQ (detector confidence, pose,
// sharpness, exposure), computed on the frames that actually become a registered reference. Sent with a registration so
// the approver sees it, and so the server can require a minimum (FACE_REGISTRATION_MIN_QUALITY). Pure functions.

export interface FrameQualityInput {
  detectionScore: number;
  /** 0-1 from computeFrontality. */
  frontality: number;
  /** Variance of the Laplacian over the face (sharpnessOfBox). */
  sharpness: number;
  /** Mean face luminance, 0-255. */
  luminance: number;
}

/** Laplacian variance at which a face crop counts as fully sharp for this score (webcam-scale frames). */
export const SHARPNESS_REFERENCE = 120;

const WEIGHTS = { detection: 0.3, pose: 0.3, sharpness: 0.25, exposure: 0.15 };

function clamp01(value: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
}

/** Variance of a 4-neighbour Laplacian over the box, on luma, sampling every `step` pixels (blur -> low variance). */
export function sharpnessOfBox(
  image: { data: Uint8ClampedArray; width: number; height: number },
  box: { x: number; y: number; width: number; height: number }, step = 2,
): number {
  const x0 = Math.max(1, Math.floor(box.x)), y0 = Math.max(1, Math.floor(box.y));
  const x1 = Math.min(image.width - 2, Math.floor(box.x + box.width)), y1 = Math.min(image.height - 2, Math.floor(box.y + box.height));
  const luma = (x: number, y: number) => {
    const i = (y * image.width + x) * 4;
    return 0.299 * image.data[i] + 0.587 * image.data[i + 1] + 0.114 * image.data[i + 2];
  };
  let count = 0, sum = 0, sumSquares = 0;
  for (let y = y0; y <= y1; y += step) {
    for (let x = x0; x <= x1; x += step) {
      const laplacian = luma(x - 1, y) + luma(x + 1, y) + luma(x, y - 1) + luma(x, y + 1) - 4 * luma(x, y);
      sum += laplacian;
      sumSquares += laplacian * laplacian;
      count += 1;
    }
  }
  if (count === 0) return 0;
  const mean = sum / count;
  return sumSquares / count - mean * mean;
}

export function frameQualityScore(input: FrameQualityInput): number {
  const detection = clamp01((input.detectionScore - 0.5) / 0.5);
  const pose = clamp01(input.frontality);
  const sharpness = clamp01(input.sharpness / SHARPNESS_REFERENCE);
  const exposure = clamp01(1 - Math.abs(input.luminance - 128) / 128);
  const score = WEIGHTS.detection * detection + WEIGHTS.pose * pose + WEIGHTS.sharpness * sharpness + WEIGHTS.exposure * exposure;
  return Math.round(score * 100) / 100;
}

/** Mean of the chosen frames' scores (null when there are none). */
export function captureQualityScore(scores: number[]): number | null {
  const usable = scores.filter(Number.isFinite);
  if (usable.length === 0) return null;
  return Math.round((usable.reduce((a, b) => a + b, 0) / usable.length) * 100) / 100;
}
