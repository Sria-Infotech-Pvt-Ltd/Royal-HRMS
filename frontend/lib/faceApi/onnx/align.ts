// Face alignment and pixel preparation for ONNX face models. Pure math (no DOM) so it is unit-tested.
//
// Recognition models of the ArcFace family expect a 112x112 crop where five facial points sit at fixed positions;
// the crop is produced with a similarity transform (rotation + uniform scale + shift) that best maps the detected
// points onto that template (least squares, Umeyama 1991 without reflection).

export interface Point { x: number; y: number }

/** The standard ArcFace 112x112 five-point template: image-left eye, image-right eye, nose tip, mouth corners. */
export const ARCFACE_112_TEMPLATE: Point[] = [
  { x: 38.2946, y: 51.6963 }, { x: 73.5318, y: 51.5014 }, { x: 56.0252, y: 71.7366 },
  { x: 41.5493, y: 92.3655 }, { x: 70.7299, y: 92.2041 },
];

/** Affine map [a, b, c, d, e, f]: x' = a*x + c*y + e, y' = b*x + d*y + f (the canvas setTransform order). */
export type Affine = [number, number, number, number, number, number];

function mean(points: Point[]): Point {
  const sum = points.reduce((acc, p) => ({ x: acc.x + p.x, y: acc.y + p.y }), { x: 0, y: 0 });
  return { x: sum.x / points.length, y: sum.y / points.length };
}

/** Five points from face-api's 68 landmarks: eye centres (36-41 = image-left eye, 42-47), nose tip (30), mouth
 *  corners (48 image-left, 54 image-right). */
export function fivePointsFrom68(landmarks: Point[]): Point[] {
  if (landmarks.length !== 68) throw new Error("expected 68 landmarks");
  return [mean(landmarks.slice(36, 42)), mean(landmarks.slice(42, 48)), landmarks[30], landmarks[48], landmarks[54]];
}

/** Least-squares similarity transform taking `source` points onto `target` points. */
export function similarityTransform(source: Point[], target: Point[]): Affine {
  if (source.length !== target.length || source.length < 2) throw new Error("need matching point lists");
  const sourceMean = mean(source);
  const targetMean = mean(target);
  let dot = 0, cross = 0, sourceVariance = 0;
  for (let i = 0; i < source.length; i += 1) {
    const sx = source[i].x - sourceMean.x, sy = source[i].y - sourceMean.y;
    const tx = target[i].x - targetMean.x, ty = target[i].y - targetMean.y;
    dot += sx * tx + sy * ty;
    cross += sx * ty - sy * tx;
    sourceVariance += sx * sx + sy * sy;
  }
  if (sourceVariance === 0) throw new Error("degenerate points");
  const a = dot / sourceVariance;    // scale * cos(angle)
  const b = cross / sourceVariance;  // scale * sin(angle)
  return [a, b, -b, a, targetMean.x - (a * sourceMean.x - b * sourceMean.y), targetMean.y - (b * sourceMean.x + a * sourceMean.y)];
}

export function applyAffine(m: Affine, p: Point): Point {
  return { x: m[0] * p.x + m[2] * p.y + m[4], y: m[1] * p.x + m[3] * p.y + m[5] };
}

/** Square crop around a detection box, enlarged by `scale` and kept inside the image (passive-liveness models). */
export function scaledSquareCrop(
  box: { x: number; y: number; width: number; height: number }, scale: number, imageWidth: number, imageHeight: number,
): { x: number; y: number; size: number } {
  const size = Math.min(Math.max(box.width, box.height) * scale, imageWidth, imageHeight);
  const centreX = box.x + box.width / 2, centreY = box.y + box.height / 2;
  const x = Math.min(Math.max(0, centreX - size / 2), imageWidth - size);
  const y = Math.min(Math.max(0, centreY - size / 2), imageHeight - size);
  return { x, y, size };
}

/** RGBA pixels -> planar NCHW float tensor, channel order and normalisation per the model manifest. */
export function pixelsToTensor(
  rgba: Uint8ClampedArray, width: number, height: number,
  order: "RGB" | "BGR", meanValues: [number, number, number], stdValues: [number, number, number],
): Float32Array {
  const plane = width * height;
  const tensor = new Float32Array(3 * plane);
  const channels = order === "RGB" ? [0, 1, 2] : [2, 1, 0];
  for (let i = 0; i < plane; i += 1) {
    for (let c = 0; c < 3; c += 1) {
      tensor[c * plane + i] = (rgba[i * 4 + channels[c]] - meanValues[c]) / stdValues[c];
    }
  }
  return tensor;
}

/** Unit-length copy (recognition embeddings are compared by Euclidean distance between unit vectors). */
export function l2Normalize(values: ArrayLike<number>): number[] {
  let sum = 0;
  for (let i = 0; i < values.length; i += 1) sum += values[i] * values[i];
  const norm = Math.sqrt(sum);
  if (!Number.isFinite(norm) || norm === 0) return [];
  return Array.from(values, v => v / norm);
}

export function softmax(values: ArrayLike<number>): number[] {
  const max = Math.max(...Array.from(values));
  const exps = Array.from(values, v => Math.exp(v - max));
  const total = exps.reduce((a, b) => a + b, 0);
  return exps.map(v => v / total);
}
