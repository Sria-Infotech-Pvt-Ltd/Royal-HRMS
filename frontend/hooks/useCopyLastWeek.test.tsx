// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useCopyLastWeek } from "./useCopyLastWeek";

const state = vi.hoisted(() => ({ url: null as string | null, data: null as unknown, error: null as string | null }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: (url: string | null) => { state.url = url; return { data: url ? state.data : null, error: url ? state.error : null }; } }));

describe("useCopyLastWeek", () => {
  it("reads nothing until asked, then asks for the previous week", () => {
    state.data = null; state.error = null;
    const { result } = renderHook(() => useCopyLastWeek("2026-12-07", () => 0));
    expect(state.url).toBeNull();
    act(() => result.current.copyLastWeek());
    expect(state.url).toContain("2026-11-30");
  });

  it("applies the previous week once, says how many entries were copied, and lets go", () => {
    state.data = { week_start: "2026-11-30" }; state.error = null;
    const apply = vi.fn(() => 3);
    const { result } = renderHook(() => useCopyLastWeek("2026-12-07", apply));
    act(() => result.current.copyLastWeek());
    expect(apply).toHaveBeenCalledTimes(1);
    expect(result.current.message).toBe("Copied 3 entries from last week.");
    expect(result.current.isCopying).toBe(false);
  });

  it("says so when nothing could be copied or the week could not be loaded", () => {
    state.data = { week_start: "2026-11-30" }; state.error = null;
    const empty = renderHook(() => useCopyLastWeek("2026-12-07", () => 0));
    act(() => empty.result.current.copyLastWeek());
    expect(empty.result.current.message).toMatch(/^Nothing to copy/);
    state.data = null; state.error = "boom";
    const failed = renderHook(() => useCopyLastWeek("2026-12-07", () => 0));
    act(() => failed.result.current.copyLastWeek());
    expect(failed.result.current.message).toBe("Last week could not be loaded.");
  });
});
