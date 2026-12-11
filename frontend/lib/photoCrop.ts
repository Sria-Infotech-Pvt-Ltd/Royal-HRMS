// Maths for the profile photo cropper. A square box (the crop frame) shows part of the photo. The photo is scaled so it always COVERS the
// box (never leaves empty edges); `zoom` 1 is the smallest that covers it, higher zooms in. `offset` is where the photo's top-left corner
// sits inside the box (zero or negative: the photo is bigger than the box). Kept free of the DOM so it can be tested on its own.

export interface Size { width: number; height: number }
export interface Offset { x: number; y: number }
export interface SourceRect { x: number; y: number; size: number }

export const MIN_ZOOM = 1;
export const MAX_ZOOM = 4;

/** The scale at which the photo just covers a square box of `box` pixels. */
export function coverScale(photo: Size, box: number): number {
  return Math.max(box / photo.width, box / photo.height);
}

export function clampZoom(zoom: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Number.isFinite(zoom) ? zoom : MIN_ZOOM));
}

/** Keeps the photo covering the box: the offset can never be positive, nor push the far edge inside the box. */
export function clampOffset(offset: Offset, photo: Size, box: number, scale: number): Offset {
  const minX = Math.min(0, box - photo.width * scale);
  const minY = Math.min(0, box - photo.height * scale);
  return { x: Math.min(0, Math.max(minX, offset.x)), y: Math.min(0, Math.max(minY, offset.y)) };
}

/** The offset that centres the photo in the box (what the automatic crop does). */
export function centredOffset(photo: Size, box: number, scale: number): Offset {
  return clampOffset({ x: (box - photo.width * scale) / 2, y: (box - photo.height * scale) / 2 }, photo, box, scale);
}

/** Changes the zoom while keeping the point under the middle of the box where it is. */
export function zoomAroundCentre(offset: Offset, photo: Size, box: number, oldScale: number, newScale: number): Offset {
  const centreX = (box / 2 - offset.x) / oldScale;
  const centreY = (box / 2 - offset.y) / oldScale;
  return clampOffset({ x: box / 2 - centreX * newScale, y: box / 2 - centreY * newScale }, photo, box, newScale);
}

/** The square of the ORIGINAL photo (in its own pixels) that the box currently shows. */
export function sourceRect(offset: Offset, box: number, scale: number): SourceRect {
  return { x: -offset.x / scale, y: -offset.y / scale, size: box / scale };
}
