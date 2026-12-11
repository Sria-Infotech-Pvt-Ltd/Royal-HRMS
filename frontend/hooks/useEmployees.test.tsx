// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";

type Params = Record<string, string | number>;
const get = vi.fn<(url: string, config?: { params?: Params }) => Promise<unknown>>();
vi.mock("@/lib/clientApi", () => ({ default: { get: (url: string, config?: { params?: Params }) => get(url, config), patch: vi.fn() } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));
vi.mock("@/lib/auth", () => ({ getStoredUser: () => ({ is_superuser: true, branch: "" }) }));

import { useEmployees } from "./useEmployees";

const STATS = {
  total: 0, active: 0, probation: 0, onboarding: 0, notice_period: 0, exited: 0, departments: 0,
  branch_names: [], department_names: [], new_this_month: 0, needs_reporting_manager: 0,
};

beforeEach(() => {
  get.mockImplementation(url => Promise.resolve({
    data: { data: url === API.employees.stats ? STATS : { results: [], count: 0, page: 1, total_pages: 1 } },
  }));
});
afterEach(() => { cleanup(); get.mockReset(); });

/** The query parameters of the latest request to `url`. */
function lastParams(url: string): Params | undefined {
  return [...get.mock.calls].reverse().find(([called]) => called === url)?.[1]?.params;
}

async function mounted() {
  const hook = renderHook(() => useEmployees());
  await waitFor(() => expect(hook.result.current.loading).toBe(false));
  return hook;
}

describe("useEmployees > Employee Type filter", () => {
  it("asks the server for that type from page one, and narrows the KPI cards the same way", async () => {
    const { result } = await mounted();
    act(() => result.current.handlePageChange(3));
    await waitFor(() => expect(lastParams(API.employees.list)?.page).toBe(3));

    act(() => result.current.setEmploymentType("Contract"));

    await waitFor(() => expect(lastParams(API.employees.list)).toEqual({ page: 1, employee_type: "Contract" }));
    await waitFor(() => expect(lastParams(API.employees.stats)).toEqual({ employee_type: "Contract" }));
    expect(result.current.hasActiveFilters).toBe(true);
  });

  it("combines with the department, status and search filters in one request", async () => {
    const { result } = await mounted();
    act(() => { result.current.setDept("Engineering"); result.current.setStatus("active"); result.current.setEmploymentType("Intern"); });
    act(() => result.current.setSearch("asha"));

    await waitFor(() => expect(lastParams(API.employees.list)).toEqual({
      page: 1, search: "asha", department: "Engineering", status: "active", employee_type: "Intern",
    }));
  });

  it("is reset by Clear filters together with every other filter", async () => {
    const { result } = await mounted();
    act(() => result.current.setEmploymentType("unassigned"));
    await waitFor(() => expect(lastParams(API.employees.list)).toEqual({ page: 1, employee_type: "unassigned" }));

    act(() => result.current.clearFilters());

    await waitFor(() => expect(lastParams(API.employees.list)).toEqual({ page: 1 }));
    expect(result.current.employmentType).toBe("all");
    expect(result.current.hasActiveFilters).toBe(false);
  });
});
