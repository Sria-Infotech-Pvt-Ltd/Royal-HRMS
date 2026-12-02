// Canvas glue for ONNX face models: cut the face out of a captured frame the way each model expects (aligned 112x112
// for recognition, an enlarged square around the face for passive liveness) and return its RGBA pixels.
import {
  ARCFACE_112_TEMPLATE, fivePointsFrom68, scaledSquareCrop, similarityTransform, type Point,
} from "@/lib/faceApi/onnx/align";

function offscreen(width: number, height: number): CanvasRenderingContext2D {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) throw new Error("2D canvas unavailable");
  return context;
}

/** Aligned crop: the five facial points land on the ArcFace template (scaled to the model's input size). */
export function alignedCropPixels(frame: HTMLCanvasElement, landmarks68: Point[], width: number, height: number): Uint8ClampedArray {
  const target = ARCFACE_112_TEMPLATE.map(p => ({ x: (p.x * width) / 112, y: (p.y * height) / 112 }));
  const [a, b, c, d, e, f] = similarityTransform(fivePointsFrom68(landmarks68), target);
  const context = offscreen(width, height);
  context.setTransform(a, b, c, d, e, f);
  context.drawImage(frame, 0, 0);
  return context.getImageData(0, 0, width, height).data;
}

/** Enlarged square around the detection box, resized to the model's input size. */
export function boxCropPixels(
  frame: HTMLCanvasElement, box: { x: number; y: number; width: number; height: number },
  scale: number, width: number, height: number,
): Uint8ClampedArray {
  const crop = scaledSquareCrop(box, scale, frame.width, frame.height);
  const context = offscreen(width, height);
  context.drawImage(frame, crop.x, crop.y, crop.size, crop.size, 0, 0, width, height);
  return context.getImageData(0, 0, width, height).data;
}
