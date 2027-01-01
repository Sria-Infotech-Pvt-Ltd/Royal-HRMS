// @vitest-environment jsdom
// Position changes, appraisals and onboarding on the My Approvals overview: who gets which row, its count, and where it leads.
import { cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const held = vi.hoisted(() => ({ permissions: [] as string[], urls: [] as string[] }));
const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: (code: string) => held.permissions.includes(code) }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    if (url) held.urls.push(url);
    return { data: url ? { count: url.includes("position-changes") ? 4 : 2 } : null, loading: false, error: null, refetch: vi.fn() };
  },
}));

import { useWiderInboxRows } from "./useWiderInboxRows";

const rowsFor = (access: { canSeePositionChanges: boolean; canApproveAppraisals: boolean }) => renderHook(() => useWiderInboxRows(access)).result.current;

beforeEach(() => { held.permissions = []; held.urls = []; push.mockReset(); });
afterEach(cleanup);

describe("useWiderInboxRows", () => {
  it("adds nothing, and asks the server nothing, for somebody with none of these duties", () => {
    expect(rowsFor({ canSeePositionChanges: false, canApproveAppraisals: false })).toEqual([]);
    expect(held.urls).toEqual([]);
  });

  it("counts the position changes waiting for HR", () => {
    held.permissions = ["employees.approve", "employees.edit"];
    const [row] = rowsFor({ canSeePositionChanges: true, canApproveAppraisals: false });
    expect([row.key, row.pending, row.mine, row.section]).toEqual(["position_changes", 4, 4, "position_changes"]);
    expect(held.urls[0]).toContain("status=pending_hr");
  });

  it("gives a manager who only raises requests the row without a number", () => {
    const [row] = rowsFor({ canSeePositionChanges: true, canApproveAppraisals: false });
    expect([row.pending, row.mine]).toEqual([null, null]);
    expect(held.urls).toEqual([]);
  });

  it("counts appraisals and opens onboarding approvals on their own page", () => {
    held.permissions = ["onboarding.approve"];
    const [appraisals, onboarding] = rowsFor({ canSeePositionChanges: false, canApproveAppraisals: true });
    expect([appraisals.section, appraisals.pending]).toEqual(["appraisals", 2]);
    onboarding.open?.();
    expect(push).toHaveBeenCalledWith("/dashboard/candidate-review?tab=onboarding");
  });
});
