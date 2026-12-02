// When does a liveness window run out? Normally after `baseMs`. But when the person has clearly been in front of the
// camera the whole time and the head turn simply has not registered yet (a small turn, a slow device), failing them
// at `baseMs` only produces a "Couldn't confirm you're live" retry - so the window stretches once, to `extendedMs`.
// Nothing about WHAT passes liveness changes: a head turn is still required; this only gives it more time.

export interface LivenessWindowInput {
  elapsedMs: number;
  baseMs: number;
  extendedMs: number;
  /** Preview frames since the window started, and how many of them had a face. */
  totalFrames: number;
  faceFrames: number;
  turnSeen: boolean;
}

/** Share of frames that must have shown a face for the window to stretch. */
export const MIN_FACE_PRESENCE_TO_EXTEND = 0.7;

export function isLivenessWindowOver(input: LivenessWindowInput): boolean {
  if (input.elapsedMs <= input.baseMs) return false;
  const presence = input.totalFrames > 0 ? input.faceFrames / input.totalFrames : 0;
  const mayExtend = !input.turnSeen && presence >= MIN_FACE_PRESENCE_TO_EXTEND && input.extendedMs > input.baseMs;
  return mayExtend ? input.elapsedMs > input.extendedMs : true;
}
