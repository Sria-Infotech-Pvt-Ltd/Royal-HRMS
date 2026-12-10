// The one small face picture a punch capture sends for the server's own check (TEAM_CONTEXT plan Phase 3, switch
// NEXT_PUBLIC_FACE_SERVER_CROP=1 together with the server's FACE_SERVER_CROP_CHECK). Cut from the SAME best frame the
// descriptor came from, 160x160 JPEG (a few KB). It travels only inside the capture-signals request (never in the
// punch itself), is held encrypted on the server until the punch reads it, and is deleted after the check.
import type { Box } from "./pixelGate";

export const CROP_SIZE = 160;
export const CROP_MARGIN = 1.6;          // crop side = face box's longer side x this (room for the whole head)
export const CROP_JPEG_QUALITY = 0.9;
export const MAX_CROP_BASE64_CHARS = 64_000; // the server's limit (services_face_signals.MAX_FACE_CROP_CHARS)

/** Square around the face, kept inside the frame (shifted, then trimmed). null for an unusable box/frame. */
export function faceCropRect(box: Box, frame: { width: number; height: number }): Box | null {
  if (frame.width <= 0 || frame.height <= 0 || box.width <= 0 || box.height <= 0) return null;
  const side = Math.min(Math.round(Math.max(box.width, box.height) * CROP_MARGIN), frame.width, frame.height);
  const centreX = box.x + box.width / 2;
  const centreY = box.y + box.height / 2;
  const x = Math.round(Math.min(Math.max(centreX - side / 2, 0), frame.width - side));
  const y = Math.round(Math.min(Math.max(centreY - side / 2, 0), frame.height - side));
  return { x, y, width: side, height: side };
}

/** Base64 JPEG (no "data:" prefix) of the face, or null when it cannot be made or would be too large. */
export function encodeFaceCrop(frame: HTMLCanvasElement, box: Box): string | null {
  const rect = faceCropRect(box, { width: frame.width, height: frame.height });
  if (!rect) return null;
  const canvas = document.createElement("canvas");
  canvas.width = CROP_SIZE;
  canvas.height = CROP_SIZE;
  const context = canvas.getContext("2d");
  if (!context) return null;
  context.drawImage(frame, rect.x, rect.y, rect.width, rect.height, 0, 0, CROP_SIZE, CROP_SIZE);
  const dataUrl = canvas.toDataURL("image/jpeg", CROP_JPEG_QUALITY);
  const prefix = "data:image/jpeg;base64,";
  if (!dataUrl.startsWith(prefix)) return null;
  const encoded = dataUrl.slice(prefix.length);
  return encoded.length > 0 && encoded.length <= MAX_CROP_BASE64_CHARS ? encoded : null;
}
