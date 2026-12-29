// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import { STANDARD_COLUMNS } from "@/lib/employeeDirectory";
import type { DirectoryConfig } from "@/types/employeeDirectory";

type Params = Record<string, string | number>;
type ListRequest = DirectoryConfig & { page: number };
const get = vi.fn<(url: string, config?: { params?: Params }) => Promise<unknown>>();
const post = vi.fn<(url: string, body: ListRequest) => Promise<unknown>>();
vi.mock("@/lib/clientApi", () => ({ default: {
  get: (url: string, config?: { params?: Params }) => get(url, config), post: (url: string, body: ListRequest) => post(url, body), patch: vi.fn(),
} }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));
vi.mock("@/lib/auth", () => ({ getStoredUser: () => ({ is_superuser: true, branch: "" }) }));

import { useEmployees, type DirectoryLayout } from "./useEmployees";

const STATS = {
  total: 0, active: 0, probation: 0, onboarding: 0, notice_period: 0, exited: 0, departments: 0,
  branch_names: [], department_names: [], new_this_month: 0, needs_reporting_manager: 0,
};

beforeEach(() => {
  get.mockResolvedValue({ data: { data: STATS } });
  post.mockResolvedValue({ data: { data: { results: [], count: 0, page: 1, total_pages: 1 } } });
});
afterEach(() => { cleanup(); get.mockReset(); post.mockReset(); });

/** The query parameters of the latest request to `url`. */
function lastParams(url: string): Params | undefined {
  return [...get.mock.calls].reverse().find(([called]) => called === url)?.[1]?.params;
}

/** The toolbar filters and page of the latest request for the list. */
function lastList(): Record<string, unknown> | undefined {
  const [url, body] = post.mock.lastCall ?? [];
  return url === API.employees.directory.list && body ? { page: body.page, ...body.toolbar } : undefined;
}

async function mounted(layout?: DirectoryLayout) {
  const hook = renderHook(props => useEmployees(props), { initialProps: layout });
  await waitFor(() => expect(hook.result.current.loading).toBe(false));
  return hook;
}

describe("useEmployees > Employee Type filter", () => {
  it("asks the server for that type from page one, and narrows the KPI cards the same way", async () => {
    const { result } = await mounted();
    act(() => result.current.handlePageChange(3));
    await waitFor(() => expect(lastList()?.page).toBe(3));

    act(() => result.current.setEmploymentType("Contract"));

    await waitFor(() => expect(lastList()).toEqual({ page: 1, employee_type: "Contract" }));
    await waitFor(() => expect(lastParams(API.employees.stats)).toEqual({ employee_type: "Contract" }));
    expect(result.current.hasActiveFilters).toBe(true);
  });

  it("combines with the department, status and search filters in one request", async () => {
    const { result } = await mounted();
    act(() => { result.current.setDept("Engineering"); result.current.setStatus("active"); result.current.setEmploymentType("Intern"); });
    act(() => result.current.setSearch("asha"));

    await waitFor(() => expect(lastList()).toEqual({
      page: 1, search: "asha", department: "Engineering", status: "active", employee_type: "Intern",
    }));
  });

  it("is reset by Clear filters together with every other filter", async () => {
    const { result } = await mounted();
    act(() => result.current.setEmploymentType("unassigned"));
    await waitFor(() => expect(lastList()).toEqual({ page: 1, employee_type: "unassigned" }));

    act(() => result.current.clearFilters());

    await waitFor(() => expect(lastList()).toEqual({ page: 1 }));
    expect(result.current.employmentType).toBe("all");
    expect(result.current.hasActiveFilters).toBe(false);
  });
});

describe("useEmployees > columns, added filters and sort", () => {
  const layout: DirectoryLayout = {
    columns: ["work_email"], filters: [{ field: "work_email", op: "is_empty", value: null }], sort: { field: "full_name", direction: "desc" }, isReady: true,
  };

  it("sends them with the list request, and asks again from page one when one changes", async () => {
    const { result, rerender } = await mounted(layout);
    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.lastCall?.[1]).toEqual({ columns: layout.columns, filters: layout.filters, sort: layout.sort, toolbar: {}, page: 1 });
    act(() => result.current.handlePageChange(2));
    await waitFor(() => expect(lastList()?.page).toBe(2));

    rerender({ ...layout, sort: null });

    await waitFor(() => expect(post.mock.lastCall?.[1]).toEqual({ columns: layout.columns, filters: layout.filters, sort: null, toolbar: {}, page: 1 }));
  });

  it("waits for the default view, then asks once", async () => {
    const { rerender, result } = renderHook(props => useEmployees(props), { initialProps: { ...layout, isReady: false } });
    expect(post).not.toHaveBeenCalled();
    rerender(layout);
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(post).toHaveBeenCalledTimes(1);
  });

  it("shows the standard columns when nobody chose any", async () => {
    await mounted();
    expect(post.mock.lastCall?.[1].columns).toEqual(STANDARD_COLUMNS);
  });

  it("applies a whole set of toolbar filters with one request, and a refresh keeps the search and the page", async () => {
    const { result } = await mounted(layout);
    post.mockClear();
    act(() => result.current.applyToolbar({ branch: "Pune", dept: "all", status: "active", employmentType: "all", accountAccess: "all" }, "asha"));
    await waitFor(() => expect(lastList()).toEqual({ page: 1, search: "asha", branch: "Pune", status: "active" }));
    expect(post).toHaveBeenCalledTimes(1);
    act(() => result.current.refetchAll());
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(lastList()).toEqual({ page: 1, search: "asha", branch: "Pune", status: "active" });
  });
});
