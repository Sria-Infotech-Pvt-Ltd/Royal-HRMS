// "Now look straight at the camera" pause between the liveness head turn and the still capture.
//
// The liveness step ends the moment a head turn is seen, so the capture used to start while the person was still
// turned - and the frames were rejected as `not_frontal` (20% of rejected punch frames in production, Dec 2026).
// This tracker waits, on the live preview, until the face is frontal again for a couple of consecutive frames,
// and gives up after a short timeout so a slow device or a stubborn pose never blocks the flow: the capture then
// runs exactly as before and its own quality gate still decides.
import { QUALITY_THRESHOLDS } from "@/lib/faceApi/qualityGate";

/** A small margin above the capture gate's own bar, so the frames taken right after the pause pass it. */
export const POSE_SETTLE_MIN_FRONTALITY = QUALITY_THRESHOLDS.MIN_FRONTALITY + 0.05;
/** Consecutive frontal preview frames needed (one lucky frame is not enough). */
export const POSE_SETTLE_FRAMES = 2;
/** Upper bound on the pause; afterwards the capture runs anyway. */
export const POSE_SETTLE_TIMEOUT_MS = 2500;

export const LOOK_STRAIGHT_HINT = "Now look straight at the camera";

export type PoseSettleStatus = "waiting" | "settled" | "timed_out";

export class PoseSettleTracker {
  private startedAt: number | null = null;
  private frontalFrames = 0;

  constructor(
    private readonly minFrontality: number = POSE_SETTLE_MIN_FRONTALITY,
    private readonly requiredFrames: number = POSE_SETTLE_FRAMES,
    private readonly timeoutMs: number = POSE_SETTLE_TIMEOUT_MS,
  ) {}

  get isActive(): boolean { return this.startedAt !== null; }

  /** Starts the pause (no-op when already running). */
  begin(now: number): void {
    if (this.startedAt !== null) return;
    this.startedAt = now;
    this.frontalFrames = 0;
  }

  /** One preview frame with a face. `frontality` is computeFrontality()'s 0-1 value. */
  update(frontality: number, now: number): PoseSettleStatus {
    if (this.startedAt === null) return "waiting";
    this.frontalFrames = frontality >= this.minFrontality ? this.frontalFrames + 1 : 0;
    if (this.frontalFrames >= this.requiredFrames) return "settled";
    return this.timeoutStatus(now);
  }

  /** A preview frame with no face: it breaks the run of frontal frames, and only the timeout can end the pause. */
  noFace(now: number): PoseSettleStatus {
    if (this.startedAt === null) return "waiting";
    this.frontalFrames = 0;
    return this.timeoutStatus(now);
  }

  private timeoutStatus(now: number): PoseSettleStatus {
    if (this.startedAt === null) return "waiting";
    return now - this.startedAt >= this.timeoutMs ? "timed_out" : "waiting";
  }

  elapsedMs(now: number): number {
    return this.startedAt === null ? 0 : Math.max(0, now - this.startedAt);
  }

  reset(): void {
    this.startedAt = null;
    this.frontalFrames = 0;
  }
}
