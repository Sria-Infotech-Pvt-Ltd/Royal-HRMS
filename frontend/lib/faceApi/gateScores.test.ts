import { describe, expect, it } from "vitest";
import { GateScoreSamples } from "./gateScores";

describe("GateScoreSamples", () => {
  it("is null before any frame was judged", () => {
    expect(new GateScoreSamples().summary()).toBeNull();
  });

  it("summarises detector confidence against each candidate bar", () => {
    const samples = new GateScoreSamples();
    [0.55, 0.65, 0.72, 0.78, 0.81, 0.9].forEach(score => samples.add(score, 0.9));
    expect(samples.summary()).toEqual({
      n: 6, det_p10: 0.65, det_p50: 0.78, det_p90: 0.9,
      det_ge_060: 5, det_ge_070: 4, det_ge_080: 2, front_p50: 0.9,
    });
  });

  it("ignores non-finite values and caps the sample count", () => {
    const samples = new GateScoreSamples();
    samples.add(Number.NaN, 0.9);
    samples.add(0.8, Number.POSITIVE_INFINITY);
    for (let i = 0; i < 100; i += 1) samples.add(0.85, 0.9);
    expect(samples.summary()?.n).toBe(60);
  });

  it("clear() empties it", () => {
    const samples = new GateScoreSamples();
    samples.add(0.8, 0.9);
    samples.clear();
    expect(samples.summary()).toBeNull();
  });
});
