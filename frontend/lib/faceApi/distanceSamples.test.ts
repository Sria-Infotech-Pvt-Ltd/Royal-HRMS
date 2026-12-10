import { describe, expect, it } from "vitest";
import { DistanceSamples } from "./distanceSamples";

describe("DistanceSamples", () => {
  it("is null when nothing was measured", () => {
    expect(new DistanceSamples().summary()).toBeNull();
  });

  it("summarises eye distance and what each rule said", () => {
    const samples = new DistanceSamples();
    samples.add({ iedPx: 30, boxWidthPx: 75, ratioCode: "too_far", pixelCode: "too_far" });
    samples.add({ iedPx: 45, boxWidthPx: 110, ratioCode: "too_far", pixelCode: null });
    samples.add({ iedPx: 60, boxWidthPx: 150, ratioCode: null, pixelCode: null });
    samples.add({ iedPx: 61, boxWidthPx: 600, ratioCode: null, pixelCode: "too_close" });
    const summary = samples.summary();
    expect(summary).toMatchObject({
      n: 4, ratio_ok: 2, pixel_ok: 2, rescued: 1, newly_refused: 1, preview_too_far: 0, preview_rescued: 0,
    });
    expect(summary?.ied_p50).toBeGreaterThanOrEqual(45);
    expect(summary?.ied_p10).toBe(30);
    expect(summary?.ied_p90).toBe(61);
  });

  it("counts live-preview too-far frames and how many pixels would rescue", () => {
    const samples = new DistanceSamples();
    samples.addPreviewTooFar(true);
    samples.addPreviewTooFar(false);
    samples.addPreviewTooFar(true);
    expect(samples.summary()).toMatchObject({ n: 0, preview_too_far: 3, preview_rescued: 2, ied_p50: 0 });
  });

  it("ignores non-finite values and caps the sample count", () => {
    const samples = new DistanceSamples();
    samples.add({ iedPx: Number.NaN, boxWidthPx: 10, ratioCode: null, pixelCode: null });
    for (let i = 0; i < 100; i += 1) samples.add({ iedPx: 50, boxWidthPx: 120, ratioCode: null, pixelCode: null });
    expect(samples.summary()?.n).toBe(60);
  });

  it("clear() starts a fresh session", () => {
    const samples = new DistanceSamples();
    samples.add({ iedPx: 50, boxWidthPx: 120, ratioCode: null, pixelCode: null });
    samples.addPreviewTooFar(true);
    samples.clear();
    expect(samples.summary()).toBeNull();
  });

  it("stays small enough for the server's 4000-character details limit", () => {
    const samples = new DistanceSamples();
    for (let i = 0; i < 60; i += 1) samples.add({ iedPx: 50.123456, boxWidthPx: 120.98765, ratioCode: "too_far", pixelCode: null });
    expect(JSON.stringify(samples.summary()).length).toBeLessThan(400);
  });
});
