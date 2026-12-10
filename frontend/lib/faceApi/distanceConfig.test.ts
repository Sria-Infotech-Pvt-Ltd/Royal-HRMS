import { afterEach, describe, expect, it, vi } from "vitest";
import {
  distanceSwitches, isAutoZoomEnabled, isHdCameraEnabled, isPixelGateEnabled, isRoiDetectEnabled, minInterEyePixels,
  PUNCH_MIN_IED, REGISTER_MIN_IED,
} from "./distanceConfig";

afterEach(() => vi.unstubAllEnvs());

describe("distance switches", () => {
  it.each([
    ["HD camera", isHdCameraEnabled],
    ["ROI detect", isRoiDetectEnabled],
    ["pixel gate", isPixelGateEnabled],
    ["auto zoom", isAutoZoomEnabled],
  ])("%s is OFF unless the value is exactly 1", (_name, isOn) => {
    expect(isOn(undefined)).toBe(false);
    expect(isOn("")).toBe(false);
    expect(isOn("0")).toBe(false);
    expect(isOn("true")).toBe(false);
    expect(isOn(" 1")).toBe(false);
    expect(isOn("1")).toBe(true);
  });

  it("are all OFF in a build without the variables", () => {
    vi.stubEnv("NEXT_PUBLIC_FACE_HD_CAMERA", "");
    vi.stubEnv("NEXT_PUBLIC_FACE_ROI_DETECT", "");
    vi.stubEnv("NEXT_PUBLIC_FACE_PIXEL_GATE", "");
    vi.stubEnv("NEXT_PUBLIC_FACE_AUTO_ZOOM", "");
    expect(distanceSwitches()).toEqual({ hd_camera: false, roi_detect: false, pixel_gate: false, auto_zoom: false });
  });
});

describe("minInterEyePixels", () => {
  it("uses the defaults when nothing is set", () => {
    expect(minInterEyePixels("verify", undefined, undefined)).toBe(PUNCH_MIN_IED.fallback);
    expect(minInterEyePixels("register", undefined, undefined)).toBe(REGISTER_MIN_IED.fallback);
  });
  it("keeps registration stricter than a punch by default", () => {
    expect(REGISTER_MIN_IED.fallback).toBeGreaterThan(PUNCH_MIN_IED.fallback);
  });
  it("accepts in-range values", () => {
    expect(minInterEyePixels("verify", "36", undefined)).toBe(36);
    expect(minInterEyePixels("register", undefined, "56")).toBe(56);
  });
  it.each(["31", "51", "abc", "-5", "Infinity"])("falls back for an out-of-range punch value %s", raw => {
    expect(minInterEyePixels("verify", raw, undefined)).toBe(PUNCH_MIN_IED.fallback);
  });
  it.each(["43", "65", "x"])("falls back for an out-of-range registration value %s", raw => {
    expect(minInterEyePixels("register", undefined, raw)).toBe(REGISTER_MIN_IED.fallback);
  });
  it("never lets the punch value lower the registration floor", () => {
    expect(minInterEyePixels("register", "32", undefined)).toBe(REGISTER_MIN_IED.fallback);
  });
});
