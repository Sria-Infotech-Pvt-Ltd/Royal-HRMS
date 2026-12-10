// Detector-confidence and frontality samples from the still frames the capture gate judged, summarised per session
// for telemetry. This is the data that picks NEXT_PUBLIC_FACE_VERIFY_MIN_DETECTION (flowConfig.ts): for each candidate
// bar it shows how many of the frames that DID contain one face would have cleared it. Numbers only, never images.

/** Bars reported on: the candidate settings for the punch-time detection bar. */
export const DETECTION_BARS = [0.6, 0.7, 0.8] as const;
const MAX_SAMPLES = 60;

export interface GateScoreSummary {
  /** Frames with exactly one face that the gate judged. */
  n: number;
  det_p10: number;
  det_p50: number;
  det_p90: number;
  /** How many of the n frames scored at or above 0.6 / 0.7 / 0.8. */
  det_ge_060: number;
  det_ge_070: number;
  det_ge_080: number;
  front_p50: number;
}

function percentile(sorted: number[], fraction: number): number {
  const index = Math.min(sorted.length - 1, Math.max(0, Math.round(fraction * (sorted.length - 1))));
  return sorted[index];
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

export class GateScoreSamples {
  private detection: number[] = [];
  private frontality: number[] = [];

  add(detectionScore: number, frontality: number): void {
    if (!Number.isFinite(detectionScore) || !Number.isFinite(frontality)) return;
    if (this.detection.length >= MAX_SAMPLES) return;
    this.detection.push(detectionScore);
    this.frontality.push(frontality);
  }

  clear(): void {
    this.detection = [];
    this.frontality = [];
  }

  /** null when no frame was judged (e.g. the session ended before the capture step). */
  summary(): GateScoreSummary | null {
    if (this.detection.length === 0) return null;
    const det = [...this.detection].sort((a, b) => a - b);
    const front = [...this.frontality].sort((a, b) => a - b);
    const atLeast = (bar: number) => det.filter(score => score >= bar).length;
    return {
      n: det.length,
      det_p10: round2(percentile(det, 0.1)),
      det_p50: round2(percentile(det, 0.5)),
      det_p90: round2(percentile(det, 0.9)),
      det_ge_060: atLeast(DETECTION_BARS[0]),
      det_ge_070: atLeast(DETECTION_BARS[1]),
      det_ge_080: atLeast(DETECTION_BARS[2]),
      front_p50: round2(percentile(front, 0.5)),
    };
  }
}
