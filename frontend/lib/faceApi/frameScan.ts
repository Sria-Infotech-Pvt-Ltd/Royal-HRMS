// The TensorFlow-backed halves of best-frame capture (bestFrames.ts): a cheap quality-gated scan of one video frame,
// and the full descriptor extraction for a chosen frame. Kept out of useFaceLivenessCapture so the hook stays about
// flow and state.
import { faceapi } from "@/lib/faceApi/loadModels";
import { grabVideoFrame, putImageData, meanLuminanceOfBox, assessEyeOcclusion } from "@/lib/faceApi/frameCapture";
import { applyClahe } from "@/lib/faceApi/clahe";
import {
  assessFrameQuality, computeFrontality, classifyDetectedFaceCount, MULTIPLE_FACES_MESSAGE, EYE_OCCLUSION_MESSAGE,
  type FrameQualityMetrics,
} from "@/lib/faceApi/qualityGate";
import type { ScannedFrame } from "@/lib/faceApi/bestFrames";
import { frameQualityScore, sharpnessOfBox } from "@/lib/faceApi/captureQuality";
import {
  assessPixelDistance, assessRatioDistance, interEyeDistance, isBoxClipped, type Box, type Point,
} from "@/lib/faceApi/pixelGate";
import type { DistanceSample } from "@/lib/faceApi/distanceSamples";
import { roiOutputSize, roiRect, scaleBox } from "@/lib/faceApi/roiCrop";

export interface FrameScanOptions {
  normalizeLighting: boolean;
  /** Detector-confidence bar for this capture (0.8 at registration; see verifyMinDetectionScore for punches). */
  minDetectionScore: number;
  maxFrameWidth: number;
  detectorOptions: faceapi.TinyFaceDetectorOptions;
  /** Eye-distance floor for this capture (distanceConfig.minInterEyePixels) - always measured for telemetry. */
  minIedPx: number;
  /** NEXT_PUBLIC_FACE_PIXEL_GATE: the pixel rule decides "too far / too close" instead of the share of the frame. */
  pixelGate: boolean;
  /** NEXT_PUBLIC_FACE_ROI_DETECT: working canvases for the full-resolution crop. Omitted = today's single pass. */
  roiCanvases?: RoiCanvases;
}

export interface RoiCanvases { native: HTMLCanvasElement; crop: HTMLCanvasElement }

export interface FrameScanResult extends ScannedFrame<HTMLCanvasElement> {
  /** Present whenever exactly one face was found - reported to telemetry whether or not the frame passed. */
  gateSample: { detectionScore: number; frontality: number } | null;
  /** 0-1 quality of a passing frame (captureQuality.ts); 0 for a rejected one. */
  quality: number;
  /** Distance numbers whenever exactly one face was found (telemetry, plan Phase 1A). */
  distanceSample: DistanceSample | null;
  /** The face found on a passing frame, in `frame`'s own pixels - describeFrame works from it instead of finding it again. */
  face?: DetectedFace;
  /** Full-resolution crop mode only: "used" = judged on the crop, "fallback" = the crop found no single face. */
  roi?: "used" | "fallback";
}

const NOTHING: FrameScanResult = {
  frame: null, score: 0, reasons: [], codes: [], gateSample: null, quality: 0, distanceSample: null,
};

/** One found face (detection + 68 landmarks). */
export type DetectedFace = faceapi.WithFaceLandmarks<faceapi.WithFaceDetection<object>>;

/** The image a face is judged on: the reduced capture frame, or (plan Phase 1B) the full-resolution crop. */
interface JudgedImage { canvas: HTMLCanvasElement; imageData: ImageData; result: DetectedFace }

/** Whole-frame facts about the face, always taken from the reduced frame (a crop says nothing about the frame). */
interface FrameGeometry { faceWidthRatio: number; clipped: boolean }

/** What both distance rules say about one detected face. `iedPx`/`boxWidthPx` are in the judged image's pixels. */
export function measureDistance(
  leftEye: Point[], rightEye: Point[], boxWidthPx: number, geometry: FrameGeometry, minIedPx: number,
): DistanceSample {
  const iedPx = interEyeDistance(leftEye, rightEye);
  return {
    iedPx, boxWidthPx,
    ratioCode: assessRatioDistance(geometry.faceWidthRatio),
    pixelCode: assessPixelDistance({
      iedPx, faceWidthRatio: geometry.faceWidthRatio, clipped: geometry.clipped, minIedPx,
    }),
  };
}

function snapshot(source: HTMLCanvasElement): HTMLCanvasElement {
  const copy = document.createElement("canvas");
  copy.width = source.width;
  copy.height = source.height;
  copy.getContext("2d")?.drawImage(source, 0, 0);
  return copy;
}

export function frameGeometry(box: Box, frame: { width: number; height: number }): FrameGeometry {
  return { faceWidthRatio: frame.width > 0 ? box.width / frame.width : 0, clipped: isBoxClipped(box, frame) };
}

/** Copies the video's current frame at its native resolution. Must run in the same synchronous step as the reduced
 *  grab (no await between them) so both show the same video frame. */
function drawNativeFrame(video: HTMLVideoElement, canvas: HTMLCanvasElement): boolean {
  if (video.videoWidth === 0 || video.videoHeight === 0) return false;
  if (canvas.width !== video.videoWidth) canvas.width = video.videoWidth;
  if (canvas.height !== video.videoHeight) canvas.height = video.videoHeight;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return false;
  context.drawImage(video, 0, 0);
  return true;
}

/** Plan Phase 1B: cuts a square around the face out of the native frame and finds the face again on it. null (= use
 *  the reduced frame as before) when the crop is not usable or does not hold exactly one face. */
async function refineOnRoi(
  canvases: RoiCanvases, stageBox: Box, analysisWidth: number, options: FrameScanOptions,
): Promise<JudgedImage | null> {
  const { native, crop } = canvases;
  const rect = roiRect(scaleBox(stageBox, native.width / analysisWidth), { width: native.width, height: native.height });
  if (!rect) return null;
  const size = roiOutputSize(rect);
  if (crop.width !== size.width) crop.width = size.width;
  if (crop.height !== size.height) crop.height = size.height;
  const context = crop.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  context.drawImage(native, rect.x, rect.y, rect.width, rect.height, 0, 0, size.width, size.height);
  const imageData = context.getImageData(0, 0, size.width, size.height);
  if (options.normalizeLighting) {
    applyClahe(imageData);
    putImageData(crop, imageData);
  }
  const results = await faceapi.detectAllFaces(crop, options.detectorOptions).withFaceLandmarks();
  return results.length === 1 ? { canvas: crop, imageData, result: results[0] } : null;
}

/** The per-frame quality gate (and eye-occlusion check) on the judged image. */
function judgeFace(image: JudgedImage, geometry: FrameGeometry, options: FrameScanOptions): FrameScanResult {
  const { imageData, result } = image;
  const leftEye = result.landmarks.getLeftEye();
  const rightEye = result.landmarks.getRightEye();
  const metrics: FrameQualityMetrics = {
    detectionScore: result.detection.score,
    faceWidthRatio: geometry.faceWidthRatio,
    frontality: computeFrontality(leftEye, rightEye, result.landmarks.getNose()[3]),
    meanLuminance: meanLuminanceOfBox(imageData, result.detection.box),
  };
  const distanceSample = measureDistance(leftEye, rightEye, result.detection.box.width, geometry, options.minIedPx);
  if (options.pixelGate) metrics.distanceCode = distanceSample.pixelCode;
  const gateSample = { detectionScore: metrics.detectionScore, frontality: metrics.frontality };
  const quality = assessFrameQuality(metrics, options.minDetectionScore);
  if (!quality.passed) return { ...NOTHING, reasons: quality.reasons, codes: quality.codes, gateSample, distanceSample };

  // Only once the rest of the gate passed - see assessEyeOcclusion's docstring for why that keeps it conservative.
  if (assessEyeOcclusion(imageData, leftEye, rightEye).suspected) {
    return { ...NOTHING, reasons: [EYE_OCCLUSION_MESSAGE], codes: ["eye_occlusion"], gateSample, distanceSample };
  }
  const qualityScore = frameQualityScore({
    detectionScore: metrics.detectionScore, frontality: metrics.frontality,
    sharpness: sharpnessOfBox(imageData, result.detection.box), luminance: metrics.meanLuminance,
  });
  return {
    frame: snapshot(image.canvas), score: metrics.detectionScore * metrics.frontality, reasons: [], codes: [], gateSample,
    quality: qualityScore, distanceSample, face: result,
  };
}

/** Grabs the current video frame onto `workingCanvas` (CLAHE-normalised when asked), detects faces + landmarks and
 *  runs the per-frame quality gate. A passing frame comes back as its own canvas snapshot - the working canvas is
 *  reused by the next scan. Uses detectAllFaces so a second face in view is caught on the frame itself. With
 *  `roiCanvases` (NEXT_PUBLIC_FACE_ROI_DETECT) the face is then judged on a full-resolution crop instead. */
export async function scanQualityGatedFrame(
  video: HTMLVideoElement, workingCanvas: HTMLCanvasElement, options: FrameScanOptions,
): Promise<FrameScanResult> {
  let imageData: ImageData;
  let hasNative = false;
  try {
    if (options.roiCanvases) hasNative = drawNativeFrame(video, options.roiCanvases.native);
    imageData = grabVideoFrame(video, workingCanvas, options.maxFrameWidth);
  } catch {
    return NOTHING; // video not ready this instant - the next scan tries again
  }
  if (options.normalizeLighting) {
    applyClahe(imageData);
    putImageData(workingCanvas, imageData);
  }

  const results = await faceapi.detectAllFaces(workingCanvas, options.detectorOptions).withFaceLandmarks();
  const faceCount = classifyDetectedFaceCount(results.length);
  if (faceCount === "none") return { ...NOTHING, codes: ["no_face"] };
  if (faceCount === "multiple") return { ...NOTHING, reasons: [MULTIPLE_FACES_MESSAGE], codes: ["multiple_faces"] };

  const reduced: JudgedImage = { canvas: workingCanvas, imageData, result: results[0] };
  // The box is in the (possibly downscaled) frame's pixels.
  const geometry = frameGeometry(results[0].detection.box, { width: imageData.width, height: imageData.height });
  if (!options.roiCanvases || !hasNative) return judgeFace(reduced, geometry, options);
  const refined = await refineOnRoi(options.roiCanvases, results[0].detection.box, imageData.width, options);
  return { ...judgeFace(refined ?? reduced, geometry, options), roi: refined ? "used" : "fallback" };
}

export interface FacePosition {
  /** The 68 landmarks and the box on this frame - what the optional extra models (onnx/captureExtras.ts) crop from. */
  landmarks: { x: number; y: number }[];
  box: { x: number; y: number; width: number; height: number };
}

/** Where the face is on a frame, as plain numbers. */
export function facePosition(face: DetectedFace): FacePosition {
  const { box } = face.detection;
  return {
    landmarks: face.landmarks.positions.map(p => ({ x: p.x, y: p.y })),
    box: { x: box.x, y: box.y, width: box.width, height: box.height },
  };
}

/** The recognition step alone, on the face the scan already found on this very frame. It does exactly what face-api's
 *  .withFaceDescriptors() does after detection and landmarks (dlib-style alignment, crop, network), so the descriptor
 *  equals the full pipeline's and stays comparable with every stored reference. null when no face could be cut out. */
export async function describeFrame(frame: HTMLCanvasElement, face: DetectedFace): Promise<number[] | null> {
  const [crop] = await faceapi.extractFaces(frame, [face.landmarks.align(null, { useDlibAlignment: true })]);
  if (!crop) return null;
  // One input gives one descriptor (the array form is for batches).
  return Array.from(await faceapi.nets.faceRecognitionNet.computeFaceDescriptor(crop) as Float32Array);
}
