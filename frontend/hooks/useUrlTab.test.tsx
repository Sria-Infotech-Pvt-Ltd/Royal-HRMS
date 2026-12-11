// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { tabFromParam, useUrlTab, withTabParam } from "./useUrlTab";

let query = "";
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(query) }));

const TABS = ["home", "attendance", "leave"] as const;

describe("tabFromParam", () => {
  it("returns the named tab, or the default for a missing or unknown one", () => {
    expect(tabFromParam("leave", TABS, "home")).toBe("leave");
    expect(tabFromParam(null, TABS, "home")).toBe("home");
    expect(tabFromParam("payroll", TABS, "home")).toBe("home");
  });
});

describe("withTabParam", () => {
  it("sets or removes the parameter and keeps the others", () => {
    expect(withTabParam("?week=2026-12-07", "tab", "timesheet")).toBe("?week=2026-12-07&tab=timesheet");
    expect(withTabParam("?tab=leave&x=1", "tab", null)).toBe("?x=1");
    expect(withTabParam("?tab=leave", "tab", null)).toBe("");
  });
});

describe("useUrlTab", () => {
  beforeEach(() => {
    query = "";
    window.history.replaceState(null, "", "/dashboard/ess");
  });

  it("starts on the tab named in the address, so a refresh stays put", () => {
    query = "tab=attendance";
    const { result } = renderHook(() => useUrlTab(TABS, "home"));
    expect(result.current[0]).toBe("attendance");
  });

  it("starts on the default when the address names nothing valid", () => {
    query = "tab=nonsense";
    const { result } = renderHook(() => useUrlTab(TABS, "home"));
    expect(result.current[0]).toBe("home");
  });

  it("writes the picked tab into the address and keeps other parameters", () => {
    window.history.replaceState(null, "", "/dashboard/ess?view=employee");
    const { result } = renderHook(() => useUrlTab(TABS, "home"));
    act(() => result.current[1]("attendance"));
    expect(result.current[0]).toBe("attendance");
    expect(window.location.search).toBe("?view=employee&tab=attendance");
  });

  it("keeps the address clean on the default tab", () => {
    window.history.replaceState(null, "", "/dashboard/ess?tab=leave");
    const { result } = renderHook(() => useUrlTab(TABS, "home"));
    act(() => result.current[1]("home"));
    expect(window.location.search).toBe("");
  });

  it("supports another parameter name", () => {
    const { result } = renderHook(() => useUrlTab(TABS, "home", "section"));
    act(() => result.current[1]("leave"));
    expect(window.location.search).toBe("?section=leave");
  });
});
