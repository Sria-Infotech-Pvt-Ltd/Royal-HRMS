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

export interface FrameScanOptions {
  normalizeLighting: boolean;
  /** Detector-confidence bar for this capture (0.8 at registration; see verifyMinDetectionScore for punches). */
  minDetectionScore: number;
  maxFrameWidth: number;
  detectorOptions: faceapi.TinyFaceDetectorOptions;
}

export interface FrameScanResult extends ScannedFrame<HTMLCanvasElement> {
  /** Present whenever exactly one face was found - reported to telemetry whether or not the frame passed. */
  gateSample: { detectionScore: number; frontality: number } | null;
  /** 0-1 quality of a passing frame (captureQuality.ts); 0 for a rejected one. */
  quality: number;
}

const NOTHING: FrameScanResult = { frame: null, score: 0, reasons: [], codes: [], gateSample: null, quality: 0 };

function snapshot(source: HTMLCanvasElement): HTMLCanvasElement {
  const copy = document.createElement("canvas");
  copy.width = source.width;
  copy.height = source.height;
  copy.getContext("2d")?.drawImage(source, 0, 0);
  return copy;
}

/** Grabs the current video frame onto `workingCanvas` (CLAHE-normalised when asked), detects faces + landmarks and
 *  runs the per-frame quality gate. A passing frame comes back as its own canvas snapshot - the working canvas is
 *  reused by the next scan. Uses detectAllFaces so a second face in view is caught on the frame itself. */
export async function scanQualityGatedFrame(
  video: HTMLVideoElement, workingCanvas: HTMLCanvasElement, options: FrameScanOptions,
): Promise<FrameScanResult> {
  let imageData: ImageData;
  try {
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

  const result = results[0];
  const leftEye = result.landmarks.getLeftEye();
  const rightEye = result.landmarks.getRightEye();
  const metrics: FrameQualityMetrics = {
    detectionScore: result.detection.score,
    faceWidthRatio: result.detection.box.width / imageData.width, // the box is in the (possibly downscaled) frame's pixels
    frontality: computeFrontality(leftEye, rightEye, result.landmarks.getNose()[3]),
    meanLuminance: meanLuminanceOfBox(imageData, result.detection.box),
  };
  const gateSample = { detectionScore: metrics.detectionScore, frontality: metrics.frontality };
  const quality = assessFrameQuality(metrics, options.minDetectionScore);
  if (!quality.passed) return { ...NOTHING, reasons: quality.reasons, codes: quality.codes, gateSample };

  // Only once the rest of the gate passed - see assessEyeOcclusion's docstring for why that keeps it conservative.
  if (assessEyeOcclusion(imageData, leftEye, rightEye).suspected) {
    return { ...NOTHING, reasons: [EYE_OCCLUSION_MESSAGE], codes: ["eye_occlusion"], gateSample };
  }
  const qualityScore = frameQualityScore({
    detectionScore: metrics.detectionScore, frontality: metrics.frontality,
    sharpness: sharpnessOfBox(imageData, result.detection.box), luminance: metrics.meanLuminance,
  });
  return {
    frame: snapshot(workingCanvas), score: metrics.detectionScore * metrics.frontality, reasons: [], codes: [], gateSample,
    quality: qualityScore,
  };
}

export interface DescribedFrame {
  descriptor: number[];
  /** The 68 landmarks and the box on this frame - what the optional extra models (onnx/captureExtras.ts) crop from. */
  landmarks: { x: number; y: number }[];
  box: { x: number; y: number; width: number; height: number };
}

/** The full detector + landmarks + recognition pipeline on a chosen frame: the same call the capture always used, so
 *  the descriptor is comparable with every stored reference. null unless exactly one face is found. */
export async function describeFrame(
  frame: HTMLCanvasElement, detectorOptions: faceapi.TinyFaceDetectorOptions,
): Promise<DescribedFrame | null> {
  const results = await faceapi.detectAllFaces(frame, detectorOptions).withFaceLandmarks().withFaceDescriptors();
  if (results.length !== 1) return null;
  const { box } = results[0].detection;
  return {
    descriptor: Array.from(results[0].descriptor),
    landmarks: results[0].landmarks.positions.map(p => ({ x: p.x, y: p.y })),
    box: { x: box.x, y: box.y, width: box.width, height: box.height },
  };
}
