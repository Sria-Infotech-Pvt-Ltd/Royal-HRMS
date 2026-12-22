// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const ROW = {
  id: "adj-1", employee: "u-1", employee_name: "Test Employee", employee_code: "EMP001", month: "2026-11-01",
  type: "addition" as const, label: "Salary 01–15 Nov at previous CTC", amount: "11501.00",
  created_by_name: "HR", created_at: "2026-12-22T10:00:00Z",
};
const refetch = vi.fn();
const del = vi.fn();
const showToast = vi.fn();

vi.mock("@/lib/clientApi", () => ({ default: { delete: (...a: unknown[]) => del(...a), post: vi.fn(), get: vi.fn() } }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({
    data: { results: [ROW], count: 1, page: 1, page_size: 10, total_pages: 1, total_additions: 11501, total_deductions: 0 },
    loading: false, refetch,
  }),
}));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));

import PayrollAdjustments, { AdjustmentDeleteMessage } from "./PayrollAdjustments";
import { API } from "@/lib/api/endpoints";

function mount(props: Parameters<typeof PayrollAdjustments>[0] = {}) {
  const el = document.createElement("div");
  document.body.appendChild(el);
  const root = createRoot(el);
  act(() => root.render(<PayrollAdjustments {...props} />));
  const click = (b: Element | null | undefined) => act(() => { (b as HTMLButtonElement).click(); });
  const trash = () => el.querySelector('button[aria-label^="Delete adjustment"]');
  const footer = () => Array.from(el.querySelectorAll(".modal-footer button")) as HTMLButtonElement[];
  return { el, root, click, trash, footer };
}

beforeEach(() => { refetch.mockReset(); del.mockReset(); showToast.mockReset(); });

describe("Delete adjustment confirmation", () => {
  it("uses the in-app dialog (no window.confirm) with employee, code, type, description and amount", () => {
    const nativeConfirm = vi.spyOn(window, "confirm");
    const { el, root, click, trash, footer } = mount({ fixedMonth: "2026-11", onChanged: vi.fn() });
    click(trash());
    expect(nativeConfirm).not.toHaveBeenCalled();
    const text = el.querySelector(".modal-footer")?.closest("div")?.parentElement?.textContent ?? el.textContent ?? "";
    for (const s of ["Delete adjustment", "Test Employee (EMP001)", "Addition", "Salary 01–15 Nov at previous CTC", "₹11,501.00",
                     "Recompute the payroll after deleting"]) {
      expect(text).toContain(s);
    }
    expect(footer().map(b => b.textContent?.trim())).toEqual(["Cancel", "Delete Adjustment"]);
    expect(footer()[1].className).toContain("btn-danger");
    click(footer()[0]);                                                     // Cancel
    expect(del).not.toHaveBeenCalled();
    act(() => root.unmount());
  });

  it("deletes once via the existing API, refetches, toasts and notifies the run (Recompute banner)", async () => {
    let finish: () => void = () => {};
    del.mockImplementation(() => new Promise<void>(r => { finish = r; }));
    const onChanged = vi.fn();
    const { el, root, click, trash, footer } = mount({ fixedMonth: "2026-11", onChanged });
    click(trash());
    click(footer()[1]);
    click(footer()[1]);                                                     // double click → one request
    expect(del).toHaveBeenCalledTimes(1);
    expect(del).toHaveBeenCalledWith(API.payroll.adjustmentDetail("adj-1"));
    expect(el.textContent).toContain("Working…");
    await act(async () => { finish(); });
    expect(refetch).toHaveBeenCalled();
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(showToast).toHaveBeenCalledWith("Adjustment deleted.", "success");
    expect(el.querySelector(".modal-footer")).toBeNull();
    act(() => root.unmount());
  });

  it("shows the backend's error message and does not notify a change", async () => {
    del.mockRejectedValue({ response: { data: { message: "Only HR admin can delete payroll adjustments." } } });
    const onChanged = vi.fn();
    const { el, root, click, trash, footer } = mount({ fixedMonth: "2026-11", onChanged });
    click(trash());
    await act(async () => { footer()[1].click(); });
    expect(showToast).toHaveBeenCalledWith("Only HR admin can delete payroll adjustments.", "error");
    expect(el.textContent).toContain("Only HR admin can delete payroll adjustments.");
    expect(onChanged).not.toHaveBeenCalled();
    act(() => root.unmount());
  });
});

describe("AdjustmentDeleteMessage", () => {
  it("standalone Adjustments tab: Recompute hint names the month", async () => {
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = renderToStaticMarkup(<AdjustmentDeleteMessage row={{ ...ROW, type: "deduction" }} inRun={false} monthLabel="November 2026" />);
    expect(html).toContain("Deduction");
    expect(html).toContain("If payroll for November 2026 is already computed, Recompute it to apply this change.");
  });
});
