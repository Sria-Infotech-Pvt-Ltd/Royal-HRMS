// Far mode of the live preview: only when the Full-detail switch is on, only after a second without a face, and off
// again as soon as the face is big enough - so a person at normal distance never pays for the bigger detector input.
import { describe, expect, it } from "vitest";
import { FAR_MODE_AFTER_MS, FAR_MODE_EXIT_WIDTH_RATIO, FAR_MODE_OFF, nextFarMode, type FarModeState } from "./farMode";

const step = (state: FarModeState, now: number, faceWidthRatio: number | null, phase = "detecting", isEnabled = true) =>
  nextFarMode(state, { isEnabled, phase, faceWidthRatio, now });

describe("nextFarMode", () => {
  it("never turns on with the switch off", () => {
    let state = FAR_MODE_OFF;
    for (let now = 100; now <= 5_000; now += 100) state = step(state, now, null, "detecting", false);
    expect(state.isOn).toBe(false);
  });

  it("never turns on while a face is found at normal distance", () => {
    let state = FAR_MODE_OFF;
    for (let now = 100; now <= 5_000; now += 100) state = step(state, now, 0.3);
    expect(state.isOn).toBe(false);
  });

  it("turns on after a second without a face, not before", () => {
    let state = step(FAR_MODE_OFF, 1_000, null);
    state = step(state, 1_000 + FAR_MODE_AFTER_MS - 50, null);
    expect(state.isOn).toBe(false);
    state = step(state, 1_000 + FAR_MODE_AFTER_MS, null);
    expect(state.isOn).toBe(true);
  });

  it("stays on while the found face is small and goes off once it is big enough", () => {
    let state = step(step(FAR_MODE_OFF, 1_000, null), 2_100, null);
    expect(state.isOn).toBe(true);
    state = step(state, 2_200, 0.1);
    expect(state.isOn).toBe(true);
    state = step(state, 2_300, FAR_MODE_EXIT_WIDTH_RATIO);
    expect(state).toEqual({ isOn: false, noFaceSince: null, updatedAt: 2_300 });
  });

  it("is kept during liveness but never started there, and ends outside the preview steps", () => {
    let state = FAR_MODE_OFF;
    for (let now = 100; now <= 3_000; now += 100) state = step(state, now, null, "liveness_checking");
    expect(state.isOn).toBe(false);
    state = step(step(FAR_MODE_OFF, 1_000, null), 2_100, null);
    expect(step(state, 2_200, 0.1, "liveness_checking").isOn).toBe(true);
    expect(step(state, 2_200, null, "capturing")).toEqual(FAR_MODE_OFF);
  });

  it("starts afresh when the state is left over from an earlier camera session", () => {
    const state = step(step(FAR_MODE_OFF, 1_000, null), 2_100, null);
    expect(step(state, 60_000, null).isOn).toBe(false);
  });
});
