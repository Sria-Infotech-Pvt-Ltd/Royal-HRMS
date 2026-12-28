// Profile photo sizing: re-encode an image as JPEG so it lands inside the server's
// accepted range (apps.accounts.User.PROFILE_PHOTO_MIN_SIZE / MAX_SIZE).
// The search is pure (it only calls `encode`), so it is unit-testable without a canvas.

export const PHOTO_MIN_BYTES = 100 * 1024;        // 100 KB — server minimum
export const PHOTO_MAX_BYTES = 1024 * 1024;       // 1 MB   — server maximum
export const PHOTO_TARGET_BYTES = 250 * 1024;     // aim at or below ~250 KB: quick to upload, still sharp

/** Encodes the image with its longest side scaled to `dim` px at JPEG `quality`. */
export type PhotoEncoder = (dim: number, quality: number) => Promise<Blob | null>;

// Tried in order: shrink first (large sources), then enlarge (small webcam frames).
const PLAN: [number, number][] = [
  [1280, 0.92], [1280, 0.85], [1280, 0.75], [1024, 0.85], [1024, 0.7],
  [800, 0.8], [800, 0.6], [640, 0.6],
  [1600, 0.95], [2048, 0.95], [2560, 0.95],
];

/**
 * The first encoding between the minimum and the target size; else the smallest one inside
 * the accepted range; null when nothing fits (the caller shows an error).
 */
export async function fitPhoto(encode: PhotoEncoder, opts = {
  min: PHOTO_MIN_BYTES, max: PHOTO_MAX_BYTES, target: PHOTO_TARGET_BYTES,
}): Promise<Blob | null> {
  let fallback: Blob | null = null;
  for (const [dim, quality] of PLAN) {
    const blob = await encode(dim, quality);
    if (!blob) continue;
    if (blob.size >= opts.min && blob.size <= opts.target) return blob;
    if (blob.size >= opts.min && blob.size <= opts.max && (!fallback || blob.size < fallback.size)) fallback = blob;
  }
  return fallback;
}

/** A source region in image pixels. */
export interface CropRect { sx: number; sy: number; sw: number; sh: number }

/** A canvas encoder for an image / video frame. `square` crops the centre square first;
 *  `crop` encodes exactly that region (the employee's own crop). */
export function canvasEncoder(
  source: CanvasImageSource, width: number, height: number,
  { square = false, crop }: { square?: boolean; crop?: CropRect } = {},
): PhotoEncoder {
  const side = Math.min(width, height);
  const { sx, sy, sw, sh } = crop ?? (square
    ? { sx: (width - side) / 2, sy: (height - side) / 2, sw: side, sh: side }
    : { sx: 0, sy: 0, sw: width, sh: height });
  return (dim, quality) => new Promise(resolve => {
    const scale = dim / Math.max(sw, sh);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(sw * scale));
    canvas.height = Math.max(1, Math.round(sh * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) { resolve(null); return; }
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(source, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(b => resolve(b), "image/jpeg", quality);
  });
}

// ── Crop (Profile Photo modal) ───────────────────────────────────────────────────────────
// The photo is shown behind a square `view` px frame. At zoom 1 it just covers the frame;
// `x`/`y` are where the photo's top-left corner sits relative to the frame (always <= 0).

export const CROP_MAX_ZOOM = 4;

export interface CropView { zoom: number; x: number; y: number }

/** Displayed pixels per image pixel. */
export function cropScale(imgW: number, imgH: number, view: number, zoom: number): number {
  return (view / Math.min(imgW, imgH)) * zoom;
}

/** Keeps the zoom within 1 – CROP_MAX_ZOOM and the photo covering the whole frame. */
export function clampCrop(imgW: number, imgH: number, view: number, c: CropView): CropView {
  const zoom = Math.min(CROP_MAX_ZOOM, Math.max(1, c.zoom));
  const s = cropScale(imgW, imgH, view, zoom);
  const clamp = (v: number, min: number) => Math.min(0, Math.max(min, v));
  return { zoom, x: clamp(c.x, view - imgW * s), y: clamp(c.y, view - imgH * s) };
}

/** The view at zoom 1 with the photo centred in the frame. */
export function initialCrop(imgW: number, imgH: number, view: number): CropView {
  const s = cropScale(imgW, imgH, view, 1);
  return { zoom: 1, x: (view - imgW * s) / 2, y: (view - imgH * s) / 2 };
}

/** Zooms to `zoom` keeping the point at frame position (px, py) still (default: the centre). */
export function zoomCrop(
  imgW: number, imgH: number, view: number, c: CropView, zoom: number,
  px = view / 2, py = view / 2,
): CropView {
  const z = Math.min(CROP_MAX_ZOOM, Math.max(1, zoom));
  const ratio = cropScale(imgW, imgH, view, z) / cropScale(imgW, imgH, view, c.zoom);
  return clampCrop(imgW, imgH, view, { zoom: z, x: px - (px - c.x) * ratio, y: py - (py - c.y) * ratio });
}

/** The square region of the photo (in image pixels) that is inside the frame. */
export function cropRect(imgW: number, imgH: number, view: number, c: CropView): CropRect {
  const s = cropScale(imgW, imgH, view, c.zoom);
  const side = Math.min(view / s, imgW, imgH);
  return {
    sx: Math.min(Math.max(0, -c.x / s), imgW - side),
    sy: Math.min(Math.max(0, -c.y / s), imgH - side),
    sw: side, sh: side,
  };
}

/** Saves the cropped square as a JPEG inside the accepted 100 KB – 1 MB range, with the same
 *  size search camera captures use (fitPhoto): small crops are enlarged, large ones shrunk.
 *  Null when no encoding fits. */
export async function cropPhotoFile(file: Blob, crop: CropRect): Promise<File | null> {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  try {
    const blob = await fitPhoto(canvasEncoder(bitmap, bitmap.width, bitmap.height, { crop }));
    return blob ? new File([blob], "profile-photo.jpg", { type: "image/jpeg" }) : null;
  } finally {
    bitmap.close();
  }
}
