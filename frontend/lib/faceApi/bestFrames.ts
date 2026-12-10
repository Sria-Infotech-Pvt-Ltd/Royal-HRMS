// Best-frame capture: the step after liveness that turns the live camera into the final face descriptor(s).
//
// Before (Dec 2026 production data: median 6 detections/s, 62% of sessions under 8/s) every capture attempt ran
// the full detector + landmarks + RECOGNITION network, even on frames the quality gate then threw away - the
// recognition network is by far the heaviest of the three, so slow Android phones and Windows laptops got few,
// late attempts. Now:
//   1. SCAN  - cheap pass (detector + landmarks + quality gate only) over successive frames, keeping the best few
//              that pass, ranked by detector confidence x frontality, plus one spare;
//   2. DESCRIBE - run the full pipeline (the exact same detectAllFaces().withFaceLandmarks().withFaceDescriptors()
//              call used before, so descriptors stay comparable with every stored reference) on the chosen frames only.
// The quality gate, the averaging and the consistency check downstream are unchanged.
//
// Pure orchestration over injected functions, so it is unit-tested without a camera or TensorFlow.

export interface ScannedFrame<F> {
  /** Set only when the frame passed every per-frame check; it is then a candidate. */
  frame: F | null;
  /** Ranking score for candidates (higher is better). */
  score: number;
  /** User-facing causes when a face was found but rejected (see selectFailureMessage). */
  reasons: string[];
  /** Short machine-readable causes (diagnostics only). */
  codes: string[];
}

export interface BestFrameDeps<F> {
  scan: () => Promise<ScannedFrame<F>>;
  describe: (frame: F) => Promise<number[] | null>;
  sleep: (ms: number) => Promise<void>;
  isStale: () => boolean;
}

export interface BestFrameOptions {
  framesToCapture: number;
  /** Upper bound on scans before giving up. */
  maxScans: number;
  /** Pause between scans so consecutive frames are not near-duplicates. */
  intervalMs: number;
  /** Extra passing frames collected beyond framesToCapture: the weakest is dropped, and a spare covers a describe miss. */
  spare: number;
}

export type BestFrameOutcome =
  | { kind: "stale" }
  | { kind: "ok"; descriptors: number[][]; scans: number; rejectedCodes: string[][] }
  | { kind: "not_enough"; reasonsPerAttempt: string[][]; scans: number; rejectedCodes: string[][] };

interface Candidate<F> { score: number; frame: F }

function insertRanked<F>(ranked: Candidate<F>[], candidate: Candidate<F>, capacity: number): void {
  const index = ranked.findIndex(existing => candidate.score > existing.score);
  if (index === -1) ranked.push(candidate);
  else ranked.splice(index, 0, candidate);
  if (ranked.length > capacity) ranked.length = capacity;
}

export async function captureBestDescriptors<F>(deps: BestFrameDeps<F>, options: BestFrameOptions): Promise<BestFrameOutcome> {
  const capacity = options.framesToCapture + Math.max(0, options.spare);
  const ranked: Candidate<F>[] = [];
  const reasonsPerAttempt: string[][] = [];
  const rejectedCodes: string[][] = [];
  let passes = 0;
  let scans = 0;

  while (scans < options.maxScans && passes < capacity) {
    if (scans > 0) await deps.sleep(options.intervalMs);
    if (deps.isStale()) return { kind: "stale" };
    const scanned = await deps.scan();
    scans += 1;
    if (deps.isStale()) return { kind: "stale" };
    if (scanned.frame !== null) {
      passes += 1;
      insertRanked(ranked, { score: scanned.score, frame: scanned.frame }, capacity);
    } else {
      reasonsPerAttempt.push(scanned.reasons);
      rejectedCodes.push(scanned.codes.length ? scanned.codes : ["no_face"]);
    }
  }

  const descriptors: number[][] = [];
  for (const candidate of ranked) {
    if (descriptors.length >= options.framesToCapture) break;
    const descriptor = await deps.describe(candidate.frame);
    if (deps.isStale()) return { kind: "stale" };
    if (descriptor) descriptors.push(descriptor);
    else rejectedCodes.push(["describe_failed"]);
  }

  if (descriptors.length < options.framesToCapture) return { kind: "not_enough", reasonsPerAttempt, scans, rejectedCodes };
  return { kind: "ok", descriptors, scans, rejectedCodes };
}
