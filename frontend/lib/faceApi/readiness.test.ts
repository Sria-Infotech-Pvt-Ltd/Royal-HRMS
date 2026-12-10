import { describe, expect, it } from "vitest";
import { assessLiveReadiness, READINESS_HINTS, ZOOMED_TOO_FAR_HINT, type LiveReadinessInput } from "./readiness";
import { QUALITY_THRESHOLDS } from "./qualityGate";

const GOOD: LiveReadinessInput = {
  faceWidthRatio: 0.4, frontality: 0.95, insideGuide: true, detectionScore: 0.95,
  faceLuminance: 120, frameLuminance: 125,
};

describe("assessLiveReadiness - geometry blocks", () => {
  it("is ready for a well-framed, well-lit face", () => {
    const r = assessLiveReadiness(GOOD);
    expect(r).toMatchObject({ ready: true, code: null, hint: null, lowLight: false, backlit: false });
  });

  it("blocks a face that is too far", () => {
    const r = assessLiveReadiness({ ...GOOD, faceWidthRatio: QUALITY_THRESHOLDS.MIN_FACE_WIDTH_RATIO - 0.01 });
    expect(r.ready).toBe(false);
    expect(r.code).toBe("too_far");
    expect(r.hint).toBe(READINESS_HINTS.too_far);
  });

  it("asks to come closer to the camera, not to fill the frame, while the preview is zoomed", () => {
    const zoomed = assessLiveReadiness({ ...GOOD, faceWidthRatio: 0.05, isZoomed: true });
    expect(zoomed.code).toBe("too_far");
    expect(zoomed.hint).toBe(ZOOMED_TOO_FAR_HINT);
    expect(assessLiveReadiness({ ...GOOD, faceWidthRatio: 0.05, isZoomed: false }).hint).toBe(READINESS_HINTS.too_far);
  });

  it("blocks a face that is too close", () => {
    const r = assessLiveReadiness({ ...GOOD, faceWidthRatio: QUALITY_THRESHOLDS.MAX_FACE_WIDTH_RATIO + 0.01 });
    expect(r.ready).toBe(false);
    expect(r.code).toBe("too_close");
  });

  it("blocks a face outside the dotted guide (off-centre)", () => {
    const r = assessLiveReadiness({ ...GOOD, insideGuide: false });
    expect(r.ready).toBe(false);
    expect(r.code).toBe("not_centered");
  });

  it("blocks a face that is not looking at the camera", () => {
    const r = assessLiveReadiness({ ...GOOD, frontality: QUALITY_THRESHOLDS.MIN_FRONTALITY - 0.05 });
    expect(r.ready).toBe(false);
    expect(r.code).toBe("not_frontal");
  });

  it("does not judge the guide when it is not supplied", () => {
    expect(assessLiveReadiness({ ...GOOD, insideGuide: undefined }).ready).toBe(true);
  });

  it("reports the most important blocking problem first: far, then close, then off-centre, then not frontal", () => {
    const all = { ...GOOD, insideGuide: false, frontality: 0.1 };
    expect(assessLiveReadiness({ ...all, faceWidthRatio: 0.05 }).code).toBe("too_far");
    expect(assessLiveReadiness({ ...all, faceWidthRatio: 0.9 }).code).toBe("too_close");
    expect(assessLiveReadiness({ ...all, faceWidthRatio: 0.4 }).code).toBe("not_centered");
    expect(assessLiveReadiness({ ...all, faceWidthRatio: 0.4, insideGuide: true }).code).toBe("not_frontal");
  });
});

describe("assessLiveReadiness - lighting is advisory and never blocks", () => {
  it("a dark face is ready but hints, and flags lowLight for the fill light", () => {
    const r = assessLiveReadiness({ ...GOOD, faceLuminance: 30, frameLuminance: 35 });
    expect(r.ready).toBe(true);
    expect(r.code).toBe("too_dark");
    expect(r.lowLight).toBe(true);
  });

  it("a backlit face is ready but hints", () => {
    const r = assessLiveReadiness({ ...GOOD, faceLuminance: 80, frameLuminance: 200 });
    expect(r.ready).toBe(true);
    expect(r.code).toBe("backlit");
    expect(r.backlit).toBe(true);
  });

  it("low detector confidence is ready but hints", () => {
    const r = assessLiveReadiness({ ...GOOD, detectionScore: 0.5 });
    expect(r.ready).toBe(true);
    expect(r.code).toBe("low_confidence");
  });

  it("a geometry problem wins over a lighting hint", () => {
    const r = assessLiveReadiness({ ...GOOD, faceWidthRatio: 0.05, faceLuminance: 20, frameLuminance: 20 });
    expect(r.ready).toBe(false);
    expect(r.code).toBe("too_far");
    expect(r.lowLight).toBe(true); // the fill-light cue still works while the person is being moved
  });

  it("makes no lighting claim before luminance has been sampled", () => {
    const r = assessLiveReadiness({ ...GOOD, faceLuminance: null, frameLuminance: null });
    expect(r).toMatchObject({ ready: true, code: null, lowLight: false, backlit: false });
  });
});

describe("assessLiveReadiness - pixel distance rule override (plan Phase 1)", () => {
  it("without an override, the share-of-frame rule still blocks a small face", () => {
    expect(assessLiveReadiness({ ...GOOD, faceWidthRatio: 0.1 }).code).toBe("too_far");
  });
  it("a null pixel verdict lets a small-share face through", () => {
    expect(assessLiveReadiness({ ...GOOD, faceWidthRatio: 0.1, distanceCode: null })).toMatchObject({ ready: true, code: null });
  });
  it("a pixel too_far / too_close verdict blocks with the usual hint", () => {
    expect(assessLiveReadiness({ ...GOOD, distanceCode: "too_far" })).toMatchObject({ ready: false, code: "too_far", hint: READINESS_HINTS.too_far });
    expect(assessLiveReadiness({ ...GOOD, distanceCode: "too_close" })).toMatchObject({ ready: false, code: "too_close" });
  });
  it("an undefined guide (auto-zoom) is never judged off-centre", () => {
    expect(assessLiveReadiness({ ...GOOD, insideGuide: undefined, distanceCode: null }).ready).toBe(true);
  });
  it("still blocks a turned head with the override", () => {
    expect(assessLiveReadiness({ ...GOOD, distanceCode: null, frontality: 0.3 }).code).toBe("not_frontal");
  });
});
