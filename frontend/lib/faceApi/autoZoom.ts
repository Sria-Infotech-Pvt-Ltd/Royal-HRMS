// Auto-zoom for the capture preview (plan Phase 1D, NEXT_PUBLIC_FACE_AUTO_ZOOM). The preview zooms in on the face and
// pans so it sits in the dotted oval at any distance - the person no longer has to walk to one exact spot. Display
// only: detection, liveness and capture always read the camera's own frames, never this zoomed picture. Pure
// functions - testable in plain Node.
import { GUIDE } from "./guide";
import type { Box } from "./pixelGate";

export interface ZoomState {
  /** 1 = no zoom. */
  scale: number;
  /** Pan, as a fraction of the stage size, in DISPLAYED (mirrored) coordinates, applied before the scale. */
  tx: number;
  ty: number;
}

export const NO_ZOOM: ZoomState = { scale: 1, tx: 0, ty: 0 };

/** The face should fill this share of the stage width (a little inside the oval). */
export const TARGET_FACE_FRACTION = GUIDE.widthFraction * 0.8;
export const MAX_ZOOM = 2.5;
/** Share of the remaining distance covered per frame: smooth, no jumps. */
export const ZOOM_SMOOTHING = 0.2;
/** Changes smaller than this are not written to the page (no constant restyling for sub-pixel jitter). */
export const ZOOM_EPSILON = 0.003;

/** The preview stage is 4:3 (FaceCaptureStage) and the video fills it with object-fit: cover. */
const STAGE_ASPECT = 4 / 3;

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

/** The zoom that puts this face (native video pixels) at the centre of the stage at the target size. */
export function targetZoom(box: Box, video: { width: number; height: number }): ZoomState {
  if (video.width <= 0 || video.height <= 0 || box.width <= 0) return NO_ZOOM;
  const videoAspect = video.width / video.height;
  const visibleW = videoAspect > STAGE_ASPECT ? STAGE_ASPECT / videoAspect : 1;
  const visibleH = videoAspect < STAGE_ASPECT ? videoAspect / STAGE_ASPECT : 1;
  const faceFraction = box.width / video.width / visibleW;
  const scale = clamp(TARGET_FACE_FRACTION / faceFraction, 1, MAX_ZOOM);
  const centreX = 0.5 + ((box.x + box.width / 2) / video.width - 0.5) / visibleW;
  const centreY = 0.5 + ((box.y + box.height / 2) / video.height - 0.5) / visibleH;
  const displayedX = 1 - centreX; // the preview is mirrored (scaleX(-1))
  // Never pan further than the zoomed picture can cover - no empty band at the stage edge.
  const limit = 0.5 - 0.5 / scale;
  return { scale, tx: clamp(0.5 - displayedX, -limit, limit), ty: clamp(0.5 - centreY, -limit, limit) };
}

/** One smoothing step from `current` towards `target`. */
export function stepZoom(current: ZoomState, target: ZoomState, smoothing: number = ZOOM_SMOOTHING): ZoomState {
  const step = (from: number, to: number) => from + (to - from) * smoothing;
  return { scale: step(current.scale, target.scale), tx: step(current.tx, target.tx), ty: step(current.ty, target.ty) };
}

export function isSameZoom(a: ZoomState, b: ZoomState, epsilon: number = ZOOM_EPSILON): boolean {
  return Math.abs(a.scale - b.scale) < epsilon && Math.abs(a.tx - b.tx) < epsilon && Math.abs(a.ty - b.ty) < epsilon;
}

/** CSS transform for the zoom layer: pan first, then scale about the centre. */
export function zoomTransform(state: ZoomState): string {
  const pct = (value: number) => `${(value * 100).toFixed(2)}%`;
  return `scale(${state.scale.toFixed(3)}) translate(${pct(state.tx)}, ${pct(state.ty)})`;
}
