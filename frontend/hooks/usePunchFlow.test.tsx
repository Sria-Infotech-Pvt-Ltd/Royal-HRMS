// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PunchLocation } from "@/types/attendance";

type Verdict = { ok: boolean; location: PunchLocation | null };

// useClockWidget is replaced by a controllable fake: each prepareLocation() returns a promise the test settles.
const clock = {
  session: { is_clocked_in: false } as { is_clocked_in: boolean } | null,
  isLoading: false, isPunching: false, isLocating: false, isLockedOut: false, lockoutSecondsRemaining: 0,
  faceVerificationRequired: true,
  ensureFaceReady: vi.fn(() => true),
  prepareLocation: vi.fn<(mode: string) => Promise<Verdict>>(),
  punch: vi.fn(async () => true),
};
vi.mock("@/hooks/useClockWidget", () => ({ useClockWidget: () => clock }));

import { usePunchFlow } from "./usePunchFlow";

const HERE: PunchLocation = { latitude: 17.4, longitude: 78.4, accuracy: 15 };
const FACE = Array.from({ length: 128 }, () => 0.1);
let settle: (verdict: Verdict) => void;

beforeEach(() => {
  clock.session = { is_clocked_in: false };
  clock.faceVerificationRequired = true;
  clock.ensureFaceReady.mockReset().mockReturnValue(true);
  clock.punch.mockReset().mockResolvedValue(true);
  clock.prepareLocation.mockReset().mockImplementation(() => new Promise<Verdict>(resolve => { settle = resolve; }));
});
afterEach(cleanup);

function setup(onPunchSuccess = vi.fn()) {
  const view = renderHook(() => usePunchFlow({ mode: "office", onPunchSuccess }));
  return { view, onPunchSuccess };
}

describe("usePunchFlow with a face required", () => {
  it("opens the face modal at once, with the location check running alongside", async () => {
    const { view } = setup();
    act(() => { void view.result.current.handlePunch(); });
    expect(view.result.current.faceModal.isOpen).toBe(true);   // before the geofence verdict is in
    expect(clock.prepareLocation).toHaveBeenCalledWith("office");
    expect(view.result.current.isBusy).toBe(true);
  });

  it("punches with the face and the location once both are in", async () => {
    const { view, onPunchSuccess } = setup();
    act(() => { void view.result.current.handlePunch(); });
    await act(async () => { view.result.current.faceModal.onCaptured(FACE, 0.9, "session-1"); settle({ ok: true, location: HERE }); });
    expect(clock.punch).toHaveBeenCalledWith("IN", "office", HERE, FACE, 0.9, "session-1");
    expect(onPunchSuccess).toHaveBeenCalledTimes(1);
    expect(view.result.current.faceModal.isOpen).toBe(false);
  });

  it("a geofence refusal closes the modal and never punches, even if a face arrives later", async () => {
    const { view } = setup();
    act(() => { void view.result.current.handlePunch(); });
    await act(async () => { settle({ ok: false, location: null }); });
    expect(view.result.current.faceModal.isOpen).toBe(false);
    await act(async () => { view.result.current.faceModal.onCaptured(FACE, 0.9, "late"); });
    expect(clock.punch).not.toHaveBeenCalled();
  });

  it("a face captured before a refused geofence verdict is never submitted", async () => {
    const { view } = setup();
    act(() => { void view.result.current.handlePunch(); });
    await act(async () => { view.result.current.faceModal.onCaptured(FACE, 0.9, "s"); settle({ ok: false, location: null }); });
    expect(clock.punch).not.toHaveBeenCalled();
  });

  it("closing the modal voids the attempt: a late verdict neither re-opens it nor punches", async () => {
    const { view } = setup();
    act(() => { void view.result.current.handlePunch(); });
    act(() => { view.result.current.faceModal.onClose(); });
    await act(async () => { settle({ ok: true, location: HERE }); });
    expect(view.result.current.faceModal.isOpen).toBe(false);
    expect(clock.punch).not.toHaveBeenCalled();
  });

  it("a second click while an attempt is running starts nothing", async () => {
    const { view } = setup();
    act(() => { void view.result.current.handlePunch(); });
    await act(async () => { await view.result.current.handlePunch(); });
    expect(clock.prepareLocation).toHaveBeenCalledTimes(1);
  });

  it("punches OUT when already punched in", async () => {
    clock.session = { is_clocked_in: true };
    const { view } = setup();
    act(() => { void view.result.current.handlePunch(); });
    await act(async () => { view.result.current.faceModal.onCaptured(FACE, 0.9, "s"); settle({ ok: true, location: HERE }); });
    expect(clock.punch).toHaveBeenCalledWith("OUT", "office", HERE, FACE, 0.9, "s");
  });
});

describe("usePunchFlow guards", () => {
  it("not registered / pending / locked out: no location request and no camera", async () => {
    clock.ensureFaceReady.mockReturnValue(false);
    const { view } = setup();
    await act(async () => { await view.result.current.handlePunch(); });
    expect(clock.prepareLocation).not.toHaveBeenCalled();
    expect(view.result.current.faceModal.isOpen).toBe(false);
  });

  it("no face required: the location check runs first, then the punch, and no modal opens", async () => {
    clock.faceVerificationRequired = false;
    const { view, onPunchSuccess } = setup();
    let done: Promise<void> | undefined;
    act(() => { done = view.result.current.handlePunch(); });
    expect(clock.punch).not.toHaveBeenCalled();
    await act(async () => { settle({ ok: true, location: HERE }); await done; });
    expect(view.result.current.faceModal.isOpen).toBe(false);
    expect(clock.punch).toHaveBeenCalledWith("IN", "office", HERE);
    expect(onPunchSuccess).toHaveBeenCalled();
  });

  it("no face required and the geofence refuses: no punch", async () => {
    clock.faceVerificationRequired = false;
    const { view } = setup();
    let done: Promise<void> | undefined;
    act(() => { done = view.result.current.handlePunch(); });
    await act(async () => { settle({ ok: false, location: null }); await done; });
    expect(clock.punch).not.toHaveBeenCalled();
  });
});
