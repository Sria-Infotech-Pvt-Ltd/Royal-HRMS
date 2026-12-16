// Distance judged by pixels on the face, not by the face's share of the frame (plan Phase 1).
//
// Why: the old rule (face width >= 20% of the frame width, qualityGate.ts) fixes ONE distance per camera. A laptop
// webcam at a normal sitting distance (~60 cm) puts a face right at 20%, so leaning back fails, while a phone at
// arm's length passes easily. What recognition needs is enough real pixels on the face, which a higher-resolution
// camera or a full-resolution crop (roiCrop.ts) provides at a larger distance. Pure functions - testable in Node.
import { QUALITY_THRESHOLDS } from "./qualityGate";

export interface Point { x: number; y: number }
export interface Box { x: number; y: number; width: number; height: number }

export type DistanceCode = "too_far" | "too_close";

/** A face wider than this share of the frame is too close even when nothing is cut off. */
export const MAX_UNCLIPPED_FACE_WIDTH_RATIO = 0.85;
/** The face box counts as cut off when it comes within this share of the frame size of any edge. */
export const EDGE_MARGIN_FRACTION = 0.01;

function centre(points: Point[]): Point {
  if (points.length === 0) return { x: 0, y: 0 };
  const sum = points.reduce((acc, p) => ({ x: acc.x + p.x, y: acc.y + p.y }), { x: 0, y: 0 });
  return { x: sum.x / points.length, y: sum.y / points.length };
}

/** Distance between the centres of the two eye landmark groups (6 points each in the 68-point model), in pixels. */
export function interEyeDistance(leftEye: Point[], rightEye: Point[]): number {
  if (leftEye.length === 0 || rightEye.length === 0) return 0;
  const left = centre(leftEye);
  const right = centre(rightEye);
  return Math.hypot(right.x - left.x, right.y - left.y);
}

/** True when the face box touches (or overhangs) an edge of the frame - part of the face is cut off. */
export function isBoxClipped(box: Box, frame: { width: number; height: number }): boolean {
  if (frame.width <= 0 || frame.height <= 0) return false;
  const marginX = frame.width * EDGE_MARGIN_FRACTION;
  const marginY = frame.height * EDGE_MARGIN_FRACTION;
  return box.x < marginX || box.y < marginY
    || box.x + box.width > frame.width - marginX || box.y + box.height > frame.height - marginY;
}

export interface PixelDistanceInput {
  /** Eye-centre distance in the pixels the recognition network reads (see capturePixelScale for the live preview). */
  iedPx: number;
  /** Face box width / frame width, on the whole frame. */
  faceWidthRatio: number;
  /** isBoxClipped on the whole frame. */
  clipped: boolean;
  /** minInterEyePixels(purpose) - distanceConfig.ts. */
  minIedPx: number;
}

/** null = the distance is fine. "too_close" wins over "too_far" (a cut-off face can also measure small). */
export function assessPixelDistance(input: PixelDistanceInput): DistanceCode | null {
  if (input.clipped || input.faceWidthRatio > MAX_UNCLIPPED_FACE_WIDTH_RATIO) return "too_close";
  if (!Number.isFinite(input.iedPx) || input.iedPx < input.minIedPx) return "too_far";
  return null;
}

/** What the original share-of-frame rule says about the same face (kept for telemetry comparisons). */
export function assessRatioDistance(faceWidthRatio: number): DistanceCode | null {
  if (faceWidthRatio < QUALITY_THRESHOLDS.MIN_FACE_WIDTH_RATIO) return "too_far";
  if (faceWidthRatio > QUALITY_THRESHOLDS.MAX_FACE_WIDTH_RATIO) return "too_close";
  return null;
}

/**
 * Factor from the live preview's native video pixels to the pixels the capture step will hand the recognition
 * network. With the full-resolution crop (roi) on, that is the native resolution (1). Without it, the capture frame is
 * scaled down to at most `maxCaptureWidth` wide (frameCapture.grabVideoFrame), so a face that looks big enough in a
 * 1280-wide preview could still be too small once captured - the preview must judge it the same way.
 */
export function capturePixelScale(nativeWidth: number, maxCaptureWidth: number, roi: boolean): number {
  if (roi || nativeWidth <= 0 || nativeWidth <= maxCaptureWidth) return 1;
  return maxCaptureWidth / nativeWidth;
}
