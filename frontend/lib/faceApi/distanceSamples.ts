// Per-session distance numbers for telemetry (plan Phase 1A): how many pixels the faces had, and what the original
// share-of-frame rule and the pixel rule (pixelGate.ts) each said about the same frames. This is the data that picks
// NEXT_PUBLIC_FACE_PUNCH_MIN_IED / NEXT_PUBLIC_FACE_REGISTER_MIN_IED before NEXT_PUBLIC_FACE_PIXEL_GATE is switched on.
// Numbers only - never frames, images or descriptors.
import type { DistanceCode } from "./pixelGate";

const MAX_SAMPLES = 60;

export interface DistanceSample {
  /** Eye-centre distance in the pixels the recognition network reads. */
  iedPx: number;
  /** Face box width in the same pixels (gives the eye-distance / box-width ratio of this detector). */
  boxWidthPx: number;
  ratioCode: DistanceCode | null;
  pixelCode: DistanceCode | null;
}

export interface DistanceSummary {
  /** Still frames judged by the capture gate. */
  n: number;
  ied_p10: number;
  ied_p50: number;
  ied_p90: number;
  /** Median eye-distance / box-width ratio. */
  ied_box_p50: number;
  /** Frames the share-of-frame rule accepted, and frames the pixel rule would accept. */
  ratio_ok: number;
  pixel_ok: number;
  /** Frames the old rule called too far that the pixel rule would accept (the people this phase is for). */
  rescued: number;
  /** Frames the old rule accepted that the pixel rule would refuse (must stay near 0 before switching). */
  newly_refused: number;
  /** Live-preview frames the old rule called too far / of those, frames the pixel rule would accept. */
  preview_too_far: number;
  preview_rescued: number;
}

function percentile(sorted: number[], fraction: number): number {
  const index = Math.min(sorted.length - 1, Math.max(0, Math.round(fraction * (sorted.length - 1))));
  return sorted[index];
}

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

export class DistanceSamples {
  private samples: DistanceSample[] = [];
  private previewTooFar = 0;
  private previewRescued = 0;

  add(sample: DistanceSample): void {
    if (!Number.isFinite(sample.iedPx) || !Number.isFinite(sample.boxWidthPx)) return;
    if (this.samples.length >= MAX_SAMPLES) return;
    this.samples.push(sample);
  }

  /** One live-preview frame the original rule judged too far; `pixelAccepts` = what the pixel rule says. */
  addPreviewTooFar(pixelAccepts: boolean): void {
    this.previewTooFar = Math.min(10_000, this.previewTooFar + 1);
    if (pixelAccepts) this.previewRescued = Math.min(10_000, this.previewRescued + 1);
  }

  clear(): void {
    this.samples = [];
    this.previewTooFar = 0;
    this.previewRescued = 0;
  }

  /** null when nothing was measured (no judged frame and no preview too-far frame). */
  summary(): DistanceSummary | null {
    if (this.samples.length === 0 && this.previewTooFar === 0) return null;
    const ied = this.samples.map(s => s.iedPx).sort((a, b) => a - b);
    const ratios = this.samples.filter(s => s.boxWidthPx > 0).map(s => s.iedPx / s.boxWidthPx).sort((a, b) => a - b);
    const count = (test: (s: DistanceSample) => boolean) => this.samples.filter(test).length;
    return {
      n: this.samples.length,
      ied_p10: ied.length ? round1(percentile(ied, 0.1)) : 0,
      ied_p50: ied.length ? round1(percentile(ied, 0.5)) : 0,
      ied_p90: ied.length ? round1(percentile(ied, 0.9)) : 0,
      ied_box_p50: ratios.length ? Math.round(percentile(ratios, 0.5) * 100) / 100 : 0,
      ratio_ok: count(s => s.ratioCode === null),
      pixel_ok: count(s => s.pixelCode === null),
      rescued: count(s => s.ratioCode === "too_far" && s.pixelCode === null),
      newly_refused: count(s => s.ratioCode === null && s.pixelCode !== null),
      preview_too_far: this.previewTooFar,
      preview_rescued: this.previewRescued,
    };
  }
}
