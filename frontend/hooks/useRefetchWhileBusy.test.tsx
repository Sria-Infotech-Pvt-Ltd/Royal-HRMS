// @vitest-environment jsdom
import { StrictMode, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import {
  BUSY_REFETCH_FAST_MS, BUSY_REFETCH_FAST_ROUNDS, BUSY_REFETCH_SLOW_MS, useRefetchWhileBusy,
} from "./useRefetchWhileBusy";

beforeEach(() => vi.useFakeTimers());
afterEach(() => { cleanup(); vi.useRealTimers(); });

const advance = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

describe("useRefetchWhileBusy", () => {
  it("schedules nothing while nothing is running", () => {
    const refetch = vi.fn();
    renderHook(() => useRefetchWhileBusy(false, refetch));
    expect(vi.getTimerCount()).toBe(0);
    advance(10 * 60 * 1000);
    expect(refetch).not.toHaveBeenCalled();
  });

  it("refetches quickly at first, then less often", () => {
    const refetch = vi.fn();
    renderHook(() => useRefetchWhileBusy(true, refetch));
    advance(BUSY_REFETCH_FAST_MS - 1);
    expect(refetch).not.toHaveBeenCalled();
    advance(1);
    expect(refetch).toHaveBeenCalledTimes(1);

    advance(BUSY_REFETCH_FAST_MS * (BUSY_REFETCH_FAST_ROUNDS - 1));
    expect(refetch).toHaveBeenCalledTimes(BUSY_REFETCH_FAST_ROUNDS);
    advance(BUSY_REFETCH_SLOW_MS - 1);
    expect(refetch).toHaveBeenCalledTimes(BUSY_REFETCH_FAST_ROUNDS);
    advance(1);
    expect(refetch).toHaveBeenCalledTimes(BUSY_REFETCH_FAST_ROUNDS + 1);
  });

  it("stops once the work is done, and on unmount", () => {
    const refetch = vi.fn();
    const { rerender, unmount } = renderHook(({ busy }) => useRefetchWhileBusy(busy, refetch), { initialProps: { busy: true } });
    advance(BUSY_REFETCH_FAST_MS);
    rerender({ busy: false });
    advance(10 * 60 * 1000);
    expect(refetch).toHaveBeenCalledTimes(1);

    rerender({ busy: true });
    unmount();
    advance(10 * 60 * 1000);
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("uses the latest refetch without restarting the schedule", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(({ refetch }) => useRefetchWhileBusy(true, refetch), { initialProps: { refetch: first } });
    advance(BUSY_REFETCH_FAST_MS - 1);
    rerender({ refetch: second });
    advance(1);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("runs one schedule under strict mode's double effects", () => {
    const refetch = vi.fn();
    const wrapper = ({ children }: { children: ReactNode }) => <StrictMode>{children}</StrictMode>;
    renderHook(() => useRefetchWhileBusy(true, refetch), { wrapper });
    advance(BUSY_REFETCH_FAST_MS);
    expect(refetch).toHaveBeenCalledTimes(1);
  });
});
