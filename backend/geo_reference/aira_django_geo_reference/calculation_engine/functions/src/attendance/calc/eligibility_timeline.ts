import type { EligibilityState, EligibilityTimeline } from './types';

export interface Seg { startMs: number; endMs: number; state: EligibilityState }

export interface NormalizedTimeline {
  provenance: 'PROVISIONED' | 'BASELINE';
  transitions: { effectiveAtMs: number; isActive: boolean }[];
}

/** Returns a sorted copy, or null when the input cannot be trusted (it is then treated as ABSENT: everything UNKNOWN). */
export function normalizeTimeline(tl: EligibilityTimeline | null | undefined): NormalizedTimeline | null {
  if (!tl || (tl.provenance !== 'PROVISIONED' && tl.provenance !== 'BASELINE') || !Array.isArray(tl.transitions) || tl.transitions.length === 0) return null;
  const t = tl.transitions.map((x) => ({ effectiveAtMs: x.effectiveAtMs, isActive: x.isActive }));
  for (const x of t) if (!Number.isFinite(x.effectiveAtMs) || typeof x.isActive !== 'boolean') return null;
  t.sort((a, b) => a.effectiveAtMs - b.effectiveAtMs); // stable: equal instants keep their given order (later = newer)
  return { provenance: tl.provenance, transitions: t };
}

/** The eligibility state at an instant. A transition is effective from its timestamp, inclusive. */
export function stateAt(tl: NormalizedTimeline | null, ms: number): EligibilityState {
  if (!tl) return 'UNKNOWN';
  const ts = tl.transitions;
  if (ms < ts[0].effectiveAtMs) return tl.provenance === 'PROVISIONED' ? 'INACTIVE' : 'UNKNOWN';
  let lo = 0;
  let hi = ts.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (ts[mid].effectiveAtMs <= ms) lo = mid;
    else hi = mid - 1;
  }
  return ts[lo].isActive ? 'ACTIVE' : 'INACTIVE';
}

/** Contiguous eligibility segments covering [fromMs, toMs), in order. */
export function segments(tl: NormalizedTimeline | null, fromMs: number, toMs: number): Seg[] {
  if (toMs <= fromMs) return [];
  if (!tl) return [{ startMs: fromMs, endMs: toMs, state: 'UNKNOWN' }];
  const cuts = tl.transitions.map((t) => t.effectiveAtMs).filter((m) => m > fromMs && m < toMs);
  const points = [fromMs, ...[...new Set(cuts)].sort((a, b) => a - b), toMs];
  const out: Seg[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const state = stateAt(tl, points[i]);
    const last = out[out.length - 1];
    if (last && last.state === state) last.endMs = points[i + 1];
    else out.push({ startMs: points[i], endMs: points[i + 1], state });
  }
  return out;
}
