// Geometry for the two-step ("region of interest") detection of plan Phase 1B. The face is first found on the reduced
// capture frame (at most 800 px wide); the capture then cuts a generous square around it out of the camera's FULL
// resolution and runs detection + landmarks + recognition on that crop. A face 2 m away on a 1280x720 camera keeps all
// of its real pixels instead of losing 40% of them to the downscale, and the detector (which reads a 224 px input) sees
// the face at roughly half its input size instead of a small blob. Pure functions - testable in plain Node.
import type { Box } from "./pixelGate";

/** The crop is the face box grown by this share of its size on every side (room for the head and a little motion). */
export const ROI_MARGIN = 0.6;
/** Crops larger than this (face very close to an HD camera) are scaled down to it - never up. */
export const ROI_MAX_SIDE = 640;
/** A crop smaller than this is not worth a second detection pass (the face is tiny even at full resolution). */
export const ROI_MIN_SIDE = 64;

export interface CropRect { x: number; y: number; width: number; height: number }

/** `box` scaled from the reduced frame's pixels into the native frame's pixels. */
export function scaleBox(box: Box, factor: number): Box {
  return { x: box.x * factor, y: box.y * factor, width: box.width * factor, height: box.height * factor };
}

/**
 * Square crop centred on the face, grown by ROI_MARGIN on each side and kept inside the frame (shifted, then trimmed,
 * so a face near an edge keeps as much context as possible). Integer pixels. null when the frame size is unknown or
 * the crop would be too small to be useful.
 */
export function roiRect(nativeBox: Box, frame: { width: number; height: number }): CropRect | null {
  if (frame.width <= 0 || frame.height <= 0 || nativeBox.width <= 0 || nativeBox.height <= 0) return null;
  const side = Math.min(
    Math.round(Math.max(nativeBox.width, nativeBox.height) * (1 + 2 * ROI_MARGIN)), frame.width, frame.height,
  );
  if (side < ROI_MIN_SIDE) return null;
  const centreX = nativeBox.x + nativeBox.width / 2;
  const centreY = nativeBox.y + nativeBox.height / 2;
  const x = Math.round(Math.min(Math.max(centreX - side / 2, 0), frame.width - side));
  const y = Math.round(Math.min(Math.max(centreY - side / 2, 0), frame.height - side));
  return { x, y, width: side, height: side };
}

/** Output canvas size for a crop: the crop's own size, or scaled down so its longer side is at most `maxSide`. */
export function roiOutputSize(rect: CropRect, maxSide: number = ROI_MAX_SIDE): { width: number; height: number } {
  const scale = Math.min(1, maxSide / Math.max(rect.width, rect.height));
  return { width: Math.max(1, Math.round(rect.width * scale)), height: Math.max(1, Math.round(rect.height * scale)) };
}
