import { describe, expect, it } from "vitest";
import { isLivenessWindowOver, type LivenessWindowInput } from "./livenessWindow";

const BASE: LivenessWindowInput = {
  elapsedMs: 0, baseMs: 9000, extendedMs: 15000, totalFrames: 100, faceFrames: 95, turnSeen: false,
};

describe("isLivenessWindowOver", () => {
  it("is never over before the normal window ends", () => {
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 9000, faceFrames: 0 })).toBe(false);
  });

  it("stretches once when the face stayed in view and the turn has not registered yet", () => {
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 12000 })).toBe(false);
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 15001 })).toBe(true);
  });

  it("does not stretch when the face was mostly out of view", () => {
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 9001, faceFrames: 50 })).toBe(true);
  });

  it("does not stretch once a turn was seen (only the blink is missing)", () => {
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 9001, turnSeen: true })).toBe(true);
  });

  it("with the original flow (no longer window configured) it ends at the normal time", () => {
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 12001, baseMs: 12000, extendedMs: 12000 })).toBe(true);
  });

  it("no frames at all counts as no face", () => {
    expect(isLivenessWindowOver({ ...BASE, elapsedMs: 9001, totalFrames: 0, faceFrames: 0 })).toBe(true);
  });
});
