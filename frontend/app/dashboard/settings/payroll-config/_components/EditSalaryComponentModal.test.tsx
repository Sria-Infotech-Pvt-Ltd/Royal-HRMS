// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { SalaryComponent } from "@/types/payroll";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")) }));
const put = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { put: (...args: unknown[]) => put(...args) } }));

import EditSalaryComponentModal from "./EditSalaryComponentModal";

const NEXT_CYCLE = "2026-12-25";
const RELEASED_UNTIL = "2026-10-24";

function hra(changes: Partial<SalaryComponent> = {}): SalaryComponent {
  return {
    id: "c1", code: "HRA", name: "HRA", component_type: "earning", calculation_type: "percentage_of_ctc", value: "16.00",
    is_taxable: false, is_active: true, order: 1, effective_from: "2025-01-01", reset_override: false,
    affected_employee_count: 3, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...changes,
  };
}

function open(component: SalaryComponent, onSaved = vi.fn()) {
  render(
    <EditSalaryComponentModal
      structureId="s1"
      component={component}
      nextCycleDate={NEXT_CYCLE}
      releasedUntil={RELEASED_UNTIL}
      onClose={vi.fn()}
      onSaved={onSaved}
    />,
  );
  return onSaved;
}

/** The body of the one PUT the dialog sent. */
function sentBody(): Record<string, unknown> {
  expect(put).toHaveBeenCalledTimes(1);
  expect(put.mock.calls[0][0]).toBe(API.payroll.component("s1", "c1"));
  return put.mock.calls[0][1];
}

afterEach(() => { cleanup(); put.mockReset(); });

describe("EditSalaryComponentModal", () => {
  it("opens on the component's own date, even inside released payroll, and asks no move-or-keep question", () => {
    open(hra());
    expect(screen.getByDisplayValue("2025-01-01")).toBeTruthy();
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
    expect(screen.queryByRole("status")).toBeNull();   // nothing changed yet, so no released-payroll warning
  });

  it("moves the component to the date picked, so payroll uses it from then on", async () => {
    put.mockResolvedValue({ data: {} });
    const onSaved = open(hra());
    fireEvent.change(screen.getByDisplayValue("2025-01-01"), { target: { value: NEXT_CYCLE } });
    // It stops applying to released payroll from 2025-01-01 on; those payslips stay as issued.
    expect(screen.getByRole("status").textContent).toContain(RELEASED_UNTIL);
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(NEXT_CYCLE));
    const body = sentBody();
    expect(body.effective_from).toBe(NEXT_CYCLE);
    expect(body.replaces_effective_from).toBe("2025-01-01");
    expect(body).not.toHaveProperty("keep_current_settings");
  });

  it("keeps the date when only the settings change", async () => {
    put.mockResolvedValue({ data: {} });
    const onSaved = open(hra());
    fireEvent.change(screen.getByDisplayValue("16"), { target: { value: "18" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith("2025-01-01"));
    const body = sentBody();
    expect(body.value).toBe("18");
    expect(body.effective_from).toBe("2025-01-01");
    expect(body.replaces_effective_from).toBe("2025-01-01");
  });

  it("starts a change to a component in force since before payroll on the next payroll cycle", async () => {
    put.mockResolvedValue({ data: {} });
    const onSaved = open(hra({ effective_from: "1900-01-01" }));
    expect(screen.getByDisplayValue(NEXT_CYCLE)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(NEXT_CYCLE));
    expect(sentBody().effective_from).toBe(NEXT_CYCLE);
  });
});
