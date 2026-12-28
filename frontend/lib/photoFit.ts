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

/** A canvas encoder for an image / video frame. `square` crops the centre square first. */
export function canvasEncoder(
  source: CanvasImageSource, width: number, height: number, { square = false } = {},
): PhotoEncoder {
  const side = Math.min(width, height);
  const sx = square ? (width - side) / 2 : 0;
  const sy = square ? (height - side) / 2 : 0;
  const sw = square ? side : width;
  const sh = square ? side : height;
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

/** A chosen device photo is re-saved when it is under the server's 100 KB minimum (enlarged,
 *  as a camera capture is) or above the ~250 KB target (shrunk, so it uploads quickly). */
export function needsRefit(size: number): boolean {
  return size < PHOTO_MIN_BYTES || size > PHOTO_TARGET_BYTES;
}

/** Re-saves a device photo (as JPEG) inside the accepted 100 KB – 1 MB range with the same
 *  search camera captures use (fitPhoto): large photos are shrunk, small ones enlarged.
 *  Null when no encoding fits. */
export async function fitPhotoFile(file: File): Promise<File | null> {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  try {
    const blob = await fitPhoto(canvasEncoder(bitmap, bitmap.width, bitmap.height));
    if (!blob) return null;
    const name = file.name.replace(/\.[^.]+$/, "") || "profile-photo";
    return new File([blob], `${name}.jpg`, { type: "image/jpeg" });
  } finally {
    bitmap.close();
  }
}
