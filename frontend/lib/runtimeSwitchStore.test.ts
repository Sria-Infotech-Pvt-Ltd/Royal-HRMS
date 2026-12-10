// In-app switches: the per-tab store (off by default, off on failure, cached, shared request), the build-value
// precedence, and the Face ID switches it feeds (distanceConfig / flowConfig).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const clientGet = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { get: (...args: unknown[]) => clientGet(...args) } }));

import { createSwitchStore, resolveSwitch, SWITCH_LOAD_TIMEOUT_MS, SWITCH_MAX_AGE_MS } from "./runtimeSwitchStore";
import { FACE_SWITCHES_OFF, faceSwitchStore, parseFaceSwitches } from "./faceApi/runtimeSwitches";
import { isAutoZoomEnabled, isHdCameraEnabled, isPixelGateEnabled, isRoiDetectEnabled } from "./faceApi/distanceConfig";
import { isServerCropEnabled } from "./faceApi/flowConfig";

interface Flags { isOn: boolean }
const OFF: Flags = { isOn: false };
const parse = (raw: unknown): Flags => ({ isOn: (raw as { on?: unknown } | undefined)?.on === true });
const envelope = (data: unknown) => ({ data: { success: true, message: "", data } });

beforeEach(() => { clientGet.mockReset(); faceSwitchStore.reset(); });
afterEach(() => { vi.useRealTimers(); });

describe("resolveSwitch", () => {
  it("lets a build value win (exactly 1 = on) and otherwise follows the in-app switch", () => {
    expect(resolveSwitch("1", false)).toBe(true);
    expect(resolveSwitch("0", true)).toBe(false);
    expect(resolveSwitch("true", true)).toBe(false);
    expect(resolveSwitch(undefined, true)).toBe(true);
    expect(resolveSwitch("", true)).toBe(true);
    expect(resolveSwitch(undefined, false)).toBe(false);
  });
});

describe("createSwitchStore", () => {
  it("starts off and takes the server's values after load()", async () => {
    clientGet.mockResolvedValue(envelope({ on: true }));
    const store = createSwitchStore("/x/", OFF, parse);
    expect(store.get()).toEqual(OFF);
    expect(await store.load()).toEqual({ isOn: true });
    expect(store.get()).toEqual({ isOn: true });
    expect(clientGet).toHaveBeenCalledWith("/x/");
  });

  it("stays off when the request fails, and tries again on the next load()", async () => {
    clientGet.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(envelope({ on: true }));
    const store = createSwitchStore("/x/", OFF, parse);
    expect(await store.load()).toEqual(OFF);
    expect(await store.load()).toEqual({ isOn: true });
    expect(clientGet).toHaveBeenCalledTimes(2);
  });

  it("shares one request between callers and reuses fresh values until they are a minute old", async () => {
    vi.useFakeTimers();
    clientGet.mockResolvedValue(envelope({ on: true }));
    const store = createSwitchStore("/x/", OFF, parse);
    await Promise.all([store.load(), store.load()]);
    await store.load();
    expect(clientGet).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(SWITCH_MAX_AGE_MS + 1);
    await store.load();
    expect(clientGet).toHaveBeenCalledTimes(2);
  });

  it("stops waiting for a slow server but still applies its answer when it arrives", async () => {
    vi.useFakeTimers();
    let answer: (value: unknown) => void = () => {};
    clientGet.mockReturnValue(new Promise(resolve => { answer = resolve; }));
    const store = createSwitchStore("/x/", OFF, parse);
    const listener = vi.fn();
    store.subscribe(listener);
    const pending = store.load();
    await vi.advanceTimersByTimeAsync(SWITCH_LOAD_TIMEOUT_MS + 1);
    expect(await pending).toEqual(OFF); // the caller goes on, switches still off for now
    answer(envelope({ on: true }));       // the late answer (measured 3.5-12 s on a busy server)
    await vi.advanceTimersByTimeAsync(0);
    expect(store.get()).toEqual({ isOn: true });
    expect(listener).toHaveBeenCalledTimes(1);
    expect(clientGet).toHaveBeenCalledTimes(1);
  });

  it("lets a caller wait longer than the default when nothing was loaded yet", async () => {
    vi.useFakeTimers();
    let answer: (value: unknown) => void = () => {};
    clientGet.mockReturnValue(new Promise(resolve => { answer = resolve; }));
    const store = createSwitchStore("/x/", OFF, parse);
    const pending = store.load(8_000);
    await vi.advanceTimersByTimeAsync(5_000);
    answer(envelope({ on: true }));
    expect(await pending).toEqual({ isOn: true });
  });

  it("answers at once with known values once they are old, and refreshes them in the background", async () => {
    vi.useFakeTimers();
    clientGet.mockResolvedValueOnce(envelope({ on: true }));
    const store = createSwitchStore("/x/", OFF, parse);
    await store.load();
    vi.advanceTimersByTime(SWITCH_MAX_AGE_MS + 1);
    let answer: (value: unknown) => void = () => {};
    clientGet.mockReturnValueOnce(new Promise(resolve => { answer = resolve; }));
    const started = Date.now();
    expect(await store.load(8_000)).toEqual({ isOn: true }); // the old values, no waiting
    expect(Date.now() - started).toBe(0);
    expect(clientGet).toHaveBeenCalledTimes(2);
    answer(envelope({ on: false }));
    await vi.advanceTimersByTimeAsync(0);
    expect(store.get()).toEqual(OFF);
  });

  it("refresh() never waits: it only starts a request when the values are missing or old", async () => {
    vi.useFakeTimers();
    clientGet.mockReturnValue(new Promise(() => {})); // a server that never answers
    const store = createSwitchStore("/x/", OFF, parse);
    expect(store.refresh()).toBeUndefined();
    store.refresh(); // shares the request already in flight
    expect(clientGet).toHaveBeenCalledTimes(1);
    expect(store.get()).toEqual(OFF);
  });

  it("refresh() does nothing while the values are fresh", async () => {
    clientGet.mockResolvedValue(envelope({ on: true }));
    const store = createSwitchStore("/x/", OFF, parse);
    await store.load();
    store.refresh();
    expect(clientGet).toHaveBeenCalledTimes(1);
  });

  it("ignores an answer that belongs to a request made before reset()", async () => {
    let answer: (value: unknown) => void = () => {};
    clientGet.mockReturnValue(new Promise(resolve => { answer = resolve; }));
    const store = createSwitchStore("/x/", OFF, parse);
    void store.load();
    store.reset();
    answer(envelope({ on: true }));
    await Promise.resolve(); await Promise.resolve();
    expect(store.get()).toEqual(OFF);
  });

  it("tells subscribers only when a value really changes", async () => {
    vi.useFakeTimers();
    const listener = vi.fn();
    clientGet.mockResolvedValue(envelope({ on: true }));
    const store = createSwitchStore("/x/", OFF, parse);
    const unsubscribe = store.subscribe(listener);
    await store.load();
    vi.advanceTimersByTime(SWITCH_MAX_AGE_MS + 1);
    await store.load();
    expect(listener).toHaveBeenCalledTimes(1);
    unsubscribe();
    clientGet.mockResolvedValue(envelope({ on: false }));
    vi.advanceTimersByTime(SWITCH_MAX_AGE_MS + 1);
    await store.load();
    expect(listener).toHaveBeenCalledTimes(1);
  });
});

describe("Face ID switches", () => {
  it("reads only a literal true as on", () => {
    expect(parseFaceSwitches({ hd_camera: true, roi_detect: "true", pixel_gate: 1, auto_zoom: true, server_crop: true }))
      .toEqual({ hdCamera: true, roiDetect: false, pixelGate: false, autoZoom: true, serverCrop: true, serverCheckNoticeNeeded: false });
    expect(parseFaceSwitches({ server_check_notice_needed: true }).serverCheckNoticeNeeded).toBe(true);
    expect(parseFaceSwitches(null)).toEqual(FACE_SWITCHES_OFF);
  });

  it("follows the in-app switches when the build sets nothing", async () => {
    clientGet.mockResolvedValue(envelope({ hd_camera: true, roi_detect: true, pixel_gate: true, auto_zoom: true, server_crop: true }));
    expect([isHdCameraEnabled(""), isRoiDetectEnabled(""), isPixelGateEnabled(""), isAutoZoomEnabled(""), isServerCropEnabled("")])
      .toEqual([false, false, false, false, false]);
    await faceSwitchStore.load();
    expect([isHdCameraEnabled(""), isRoiDetectEnabled(""), isPixelGateEnabled(""), isAutoZoomEnabled(""), isServerCropEnabled("")])
      .toEqual([true, true, true, true, true]);
  });

  it("lets a build value override the in-app switch both ways", () => {
    expect(isAutoZoomEnabled("0", true)).toBe(false);
    expect(isAutoZoomEnabled("1", false)).toBe(true);
    expect(isServerCropEnabled("0", true)).toBe(false);
    expect(isServerCropEnabled("1", false)).toBe(true);
  });
});
