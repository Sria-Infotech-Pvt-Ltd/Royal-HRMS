// Liveness detection: proves the camera is looking at a live person, not a
// static photo held up to it, by tracking real movement across frames. A single
// still frame can never pass this; it requires landmark positions to actually
// change over a short window of time.
//
// Two independent signals are tracked:
//   1. Blink  - Eye Aspect Ratio (Soukupova & Cech) dipping and recovering.
//   2. Head turn - the nose tip shifting sideways RELATIVE TO THE EYES. A nose stands out from the face, so it only
//      does that when a real head turns; a flat photo that is slid, tilted, bent or brought closer keeps it in place.
//      A flat photo held at a steep angle also gets narrow, which a head at the same reading does not: see readPose.
// Both are normalized against the detected face's own size, so thresholds
// don't depend on how close the camera is.
//
// Which of them must be seen depends on the mode:
//   - "blink_and_turn" (the hook default; no screen uses it since Dec 2026): BOTH are required. A
//     single successful action never passes. A held photo cannot blink.
//   - "turn_only" (PUNCH IN / PUNCH OUT, and REGISTRATION since the Dec 2026 product decision): a head turn alone
//     passes. Registration accepted the weaker check knowingly (see TEAM_CONTEXT, 2026-12-08).
//     This is the quick daily check; the face is also matched against the
//     registered reference, which is the stronger control at punch time.
import type { FaceLandmarks68 } from "face-api.js";

type Point = { x: number; y: number };
type Landmarks68 = FaceLandmarks68;

const EAR_BLINK_RATIO   = 0.78; // EAR must dip below 78% of the observed "open" baseline to count as closing
const EAR_RECOVER_RATIO = 0.92; // ...then rise back above 92% of that baseline to count as re-opening
// Measured Dec 2026 with this detector on people photographed at known angles and on flat photos that were slid, tilted,
// bent, blurred, scaled and angled (numbers in TEAM_CONTEXT, 2026-12-29). Do not raise HEAD_TURN_RATIO lightly: some faces
// are no longer detected at 30 degrees, so the turn has to be recognised on the way there.
const HEAD_TURN_RATIO   = 0.10; // sideways nose shift relative to the eye centre, in eye-to-eye widths
const HEAD_TURN_FRAMES  = 2;    // in a row, so one noisy frame of a waved photo does not count (~0.07 s for a real turn)
const MIN_KEPT_WIDTH    = 0.75; // the face must keep this share of its baseline width-to-height; a photo at 45+ degrees does not
const BASELINE_SAMPLES  = 5;    // frames averaged before the "eyes open" / "centered" baseline is trusted
const EAR_HISTORY_SIZE  = 40;   // rolling window the "eyes open" baseline is read from
const EAR_BASELINE_PCT  = 0.9;  // baseline = 90th percentile of that window, not its single maximum

/** Value at fraction `p` (0-1) of the sorted samples - nearest-rank, no interpolation. */
function percentile(samples: number[], p: number): number {
  if (samples.length === 0) return 0;
  const sorted = [...samples].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
}

function median(samples: number[]): number {
  return percentile(samples, 0.5);
}

function centre(points: Point[]): Point {
  const sum = points.reduce((acc, p) => ({ x: acc.x + p.x, y: acc.y + p.y }), { x: 0, y: 0 });
  return { x: sum.x / points.length, y: sum.y / points.length };
}

interface Pose {
  /** Nose tip's sideways offset from the eye centre, in eye-to-eye widths. + = towards the frame's right. */
  noseOffset: number;
  /** Eye-to-eye width over the eye-to-mouth height. */
  widthToHeight: number;
}

/** Head pose from the landmarks alone, measured along the line through the eyes: where the face is in the frame, how big it
 *  is and how it is tilted make no difference. Null when the landmarks are degenerate. */
function readPose(landmarks: Landmarks68): Pose | null {
  const leftEye = landmarks.getLeftEye();
  const rightEye = landmarks.getRightEye();
  const left = centre(leftEye);
  const right = centre(rightEye);
  const span = distance(left, right);
  if (span === 0) return null;
  const axis = { x: (right.x - left.x) / span, y: (right.y - left.y) / span };
  const eyes = [...leftEye, ...rightEye];
  const middle = centre(eyes);
  const along = (p: Point) => (p.x - middle.x) * axis.x + (p.y - middle.y) * axis.y;
  const across = (p: Point) => (p.y - middle.y) * axis.x - (p.x - middle.x) * axis.y;
  const positions = eyes.map(along);
  const width = Math.max(...positions) - Math.min(...positions);
  const height = Math.abs(across(centre(landmarks.getMouth())));
  if (width === 0 || height === 0) return null;
  return { noseOffset: along(landmarks.getNose()[3]) / width, widthToHeight: width / height }; // nose[3] = dlib point 30, the tip
}

function distance(a: Point, b: Point): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

/** Eye Aspect Ratio for one eye's 6 landmark points, in dlib's fixed order. */
function eyeAspectRatio(eye: Point[]): number {
  const vertical1   = distance(eye[1], eye[5]);
  const vertical2   = distance(eye[2], eye[4]);
  const horizontal  = distance(eye[0], eye[3]);
  return horizontal === 0 ? 0 : (vertical1 + vertical2) / (2 * horizontal);
}

/** "blink_and_turn" (default) needs both signals. "turn_only" is the quick punch mode: a head turn alone passes. */
export type LivenessMode = "blink_and_turn" | "turn_only";

/** A head turn as the PERSON sees it: "left" = towards their own left shoulder. The detector works on the raw
 *  (un-mirrored) camera frame, where turning to your own left moves the nose tip towards the frame's right edge, so a
 *  positive nose shift means "left". (The preview is only mirrored with CSS.) */
export type TurnDirection = "left" | "right";

export function shiftTowards(direction: TurnDirection | null, ratio: number): number {
  if (direction === "left") return ratio;
  if (direction === "right") return -ratio;
  return Math.abs(ratio);
}

export interface LivenessResult {
  passed: boolean;
  score:  number; // 0-1, informational only - the backend stores it but never gates on it
  signal: "blink_and_head_turn" | "blink" | "head_turn" | null;
}

/**
 * Call `addSample` once per detected video frame, then `getResult()` at any
 * point to read the current pass/fail state. Plain mutable class (not a
 * reducer) on purpose - it's driven from a requestAnimationFrame loop where
 * triggering a React re-render per frame would be wasteful.
 */
export class LivenessTracker {
  private earBaseline = 0;
  private earSamples: number[] = [];
  private earHistory: number[] = [];
  private eyeClosed = false;
  private blinkDetected = false;
  private minEarDuringBlink = 1;

  private poseBaseline: Pose | null = null;
  private poseBaselineSamples: Pose[] = [];
  private maxHeadTurnRatio = 0;
  private headTurnDetected = false;
  private turnedFrames = 0; // current run of frames beyond HEAD_TURN_RATIO
  private wrongWayTurnSeen = false;
  // Set by a directed-turn challenge (punch only, see services_face_challenge on the server): only a turn in this
  // direction counts. null = either direction counts (registration, or the challenge switched off).
  private requiredDirection: TurnDirection | null = null;

  /** `poseBaselineFrames`: frames that make up the "looking straight" baseline (punch in/out uses fewer, see VERIFY_STABLE_FRAMES). */
  constructor(private mode: LivenessMode = "blink_and_turn", private readonly poseBaselineFrames: number = BASELINE_SAMPLES) {}

  setMode(mode: LivenessMode): void {
    this.mode = mode;
  }

  /** Changing the direction restarts the turn part of the check. */
  setRequiredDirection(direction: TurnDirection | null): void {
    if (direction === this.requiredDirection) return;
    this.requiredDirection = direction;
    this.maxHeadTurnRatio = 0;
    this.headTurnDetected = false;
    this.turnedFrames = 0;
    this.wrongWayTurnSeen = false;
  }

  addSample(landmarks: Landmarks68): void {
    this.trackBlink(landmarks);
    this.trackHeadTurn(landmarks);
  }

  private trackBlink(landmarks: Landmarks68): void {
    const ear = (eyeAspectRatio(landmarks.getLeftEye()) + eyeAspectRatio(landmarks.getRightEye())) / 2;

    this.earHistory.push(ear);
    if (this.earHistory.length > EAR_HISTORY_SIZE) this.earHistory.shift();

    if (this.earSamples.length < BASELINE_SAMPLES) {
      this.earSamples.push(ear);
      this.earBaseline = percentile(this.earHistory, EAR_BASELINE_PCT);
      return;
    }
    // "Eyes open" baseline = 90th percentile of the recent window rather than
    // its single maximum. A running max let one noisy/over-wide frame inflate
    // the baseline permanently, after which ordinary open-eye frames read as
    // "closed" - a FALSE blink that a jittery static image could trigger. A
    // percentile keeps the baseline at a genuinely open-eye level (still near
    // the maximum, so a real blink is just as detectable) while ignoring
    // isolated spikes.
    this.earBaseline = percentile(this.earHistory, EAR_BASELINE_PCT);
    if (this.earBaseline === 0) return;

    const ratio = ear / this.earBaseline;
    if (!this.eyeClosed && ratio < EAR_BLINK_RATIO) {
      this.eyeClosed = true;
      this.minEarDuringBlink = ear;
    } else if (this.eyeClosed) {
      this.minEarDuringBlink = Math.min(this.minEarDuringBlink, ear);
      if (ratio > EAR_RECOVER_RATIO) {
        this.eyeClosed = false;
        this.blinkDetected = true;
      }
    }
  }

  private trackHeadTurn(landmarks: Landmarks68): void {
    const pose = readPose(landmarks);
    if (!pose) return;

    if (this.poseBaseline === null) {
      // Median of the first few frames, not frame 1 alone - a single frame
      // caught mid-motion would otherwise mis-centre every later comparison.
      this.poseBaselineSamples.push(pose);
      if (this.poseBaselineSamples.length >= this.poseBaselineFrames) {
        this.poseBaseline = {
          noseOffset:    median(this.poseBaselineSamples.map(sample => sample.noseOffset)),
          widthToHeight: median(this.poseBaselineSamples.map(sample => sample.widthToHeight)),
        };
      }
      return;
    }

    if (pose.widthToHeight < this.poseBaseline.widthToHeight * MIN_KEPT_WIDTH) { // narrowed like an angled photo
      this.turnedFrames = 0;
      return;
    }
    const ratio = pose.noseOffset - this.poseBaseline.noseOffset;
    const shift = shiftTowards(this.requiredDirection, ratio);
    this.maxHeadTurnRatio = Math.max(this.maxHeadTurnRatio, shift);
    this.turnedFrames = shift > HEAD_TURN_RATIO ? this.turnedFrames + 1 : 0;
    if (this.turnedFrames >= HEAD_TURN_FRAMES) {
      this.headTurnDetected = true;
    }
    if (this.requiredDirection && -shiftTowards(this.requiredDirection, ratio) > HEAD_TURN_RATIO) {
      this.wrongWayTurnSeen = true; // a clear turn the other way: guidance only, it never counts
    }
  }

  /** Which of the two signals have been observed so far - for live on-screen
   *  guidance only; passing still requires getResult().passed. */
  getProgress(): { blink: boolean; turn: boolean } {
    return { blink: this.blinkDetected, turn: this.headTurnDetected };
  }

  /** True once the person clearly turned the OTHER way during a directed challenge (for an on-screen hint). */
  get turnedTheWrongWay(): boolean {
    return this.wrongWayTurnSeen && !this.headTurnDetected;
  }

  getResult(): LivenessResult {
    const blinkScore    = this.blinkDetected ? Math.min(1, 1 - this.minEarDuringBlink / (this.earBaseline || 1)) / (1 - EAR_BLINK_RATIO) : 0;
    const headTurnScore = Math.min(1, this.maxHeadTurnRatio / HEAD_TURN_RATIO);

    // A head turn is always needed. "blink_and_turn" additionally needs a
    // blink; "turn_only" does not. A blink on its own never passes either mode.
    if (this.headTurnDetected && (this.blinkDetected || this.mode === "turn_only")) {
      const score = this.blinkDetected ? (blinkScore + headTurnScore) / 2 : headTurnScore;
      return { passed: true, score: clamp01(score), signal: this.blinkDetected ? "blink_and_head_turn" : "head_turn" };
    }
    const partialSignal = this.blinkDetected ? "blink" : this.headTurnDetected ? "head_turn" : null;
    return { passed: false, score: clamp01(Math.max(blinkScore, headTurnScore) * 0.5), signal: partialSignal };
  }

  reset(): void {
    this.earBaseline = 0;
    this.earSamples = [];
    this.earHistory = [];
    this.eyeClosed = false;
    this.blinkDetected = false;
    this.minEarDuringBlink = 1;
    this.poseBaseline = null;
    this.poseBaselineSamples = [];
    this.maxHeadTurnRatio = 0;
    this.headTurnDetected = false;
    this.turnedFrames = 0;
    this.wrongWayTurnSeen = false;
  }
}

function clamp01(n: number): number {
  if (Number.isNaN(n)) return 0;
  return Math.max(0, Math.min(1, n));
}
