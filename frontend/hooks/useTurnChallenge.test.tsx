// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const requestTurnChallenge = vi.fn();
vi.mock("@/lib/faceApi/turnChallenge", () => ({
  requestTurnChallenge: (...args: unknown[]) => requestTurnChallenge(...args),
  randomDirection: () => "left",
}));

import { useTurnChallenge } from "./useTurnChallenge";
import { LivenessTracker } from "@/lib/faceApi/liveness";
import type { CaptureTelemetry } from "@/lib/faceApi/telemetry";

function refs() {
  const tracker = createRef<LivenessTracker>() as { current: LivenessTracker };
  tracker.current = new LivenessTracker("turn_only");
  vi.spyOn(tracker.current, "setRequiredDirection");
  const telemetry = { current: { recordFlag: vi.fn() } as unknown as CaptureTelemetry };
  return { tracker, telemetry };
}

beforeEach(() => { requestTurnChallenge.mockReset(); });
afterEach(cleanup);

describe("useTurnChallenge", () => {
  it("applies the server's direction to the tracker", async () => {
    requestTurnChallenge.mockResolvedValue({ direction: "right", fromServer: true });
    const { tracker, telemetry } = refs();
    const view = renderHook(() => useTurnChallenge(true, tracker, telemetry));
    await act(async () => { view.result.current.request("s1"); });
    expect(view.result.current.direction).toBe("right");
    expect(tracker.current.setRequiredDirection).toHaveBeenCalledWith("right");
    expect(telemetry.current.recordFlag).toHaveBeenCalledWith("turn_challenge", "server");
  });

  it("never lets liveness start without a direction; a late server answer is then ignored", async () => {
    let answer: (value: unknown) => void = () => undefined;
    requestTurnChallenge.mockReturnValue(new Promise(resolve => { answer = resolve; }));
    const { tracker, telemetry } = refs();
    const view = renderHook(() => useTurnChallenge(true, tracker, telemetry));
    act(() => view.result.current.request("s1"));
    act(() => view.result.current.ensure());
    expect(view.result.current.direction).toBe("left");
    await act(async () => { answer({ direction: "right", fromServer: true }); });
    expect(view.result.current.direction).toBe("left");
  });

  it("does nothing when the challenge is switched off", async () => {
    const { tracker, telemetry } = refs();
    const view = renderHook(() => useTurnChallenge(false, tracker, telemetry));
    await act(async () => { view.result.current.request("s1"); view.result.current.ensure(); });
    expect(requestTurnChallenge).not.toHaveBeenCalled();
    expect(view.result.current.direction).toBeNull();
  });

  it("an answer for a cancelled request is ignored", async () => {
    let answer: (value: unknown) => void = () => undefined;
    requestTurnChallenge.mockReturnValue(new Promise(resolve => { answer = resolve; }));
    const { tracker, telemetry } = refs();
    const view = renderHook(() => useTurnChallenge(true, tracker, telemetry));
    act(() => view.result.current.request("s1"));
    act(() => view.result.current.cancel());
    await act(async () => { answer({ direction: "right", fromServer: true }); });
    expect(view.result.current.direction).toBeNull();
  });
});
