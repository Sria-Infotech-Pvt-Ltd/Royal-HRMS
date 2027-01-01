// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { EligibleEmployee, EligibleEmployeesResponse } from "@/types/payroll";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")) }));
const responses = new Map<string, unknown>();
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => ({ data: url ? responses.get(url) ?? null : null, loading: false, error: null, refetch: vi.fn() }),
}));

import PayrollEmployeesStep from "./PayrollEmployeesStep";

afterEach(() => { cleanup(); responses.clear(); });

function employee(code: string, extra: Partial<EligibleEmployee> = {}): EligibleEmployee {
  return { id: code, employee_id: code, full_name: `Person ${code}`, department: "", designation: "", branch: "Branch A", ...extra };
}

function show(answer: Partial<EligibleEmployeesResponse>) {
  const results = answer.results ?? [employee("E1", { annual_ctc: "120000.00" })];
  responses.set(API.payroll.eligibleEmployees("cycle-1"), { count: results.length, without_ctc: [], ...answer, results });
  responses.set(API.payroll.cycle("cycle-1"), { id: "cycle-1", pay_date: "2026-04-30", payslip_count: 0 });
  render(<PayrollEmployeesStep cycleId="cycle-1" selection={{ codes: new Set(results.map(row => row.employee_id)), total: results.length }}
    onSelectionChange={vi.fn()} onNext={vi.fn()} onBack={vi.fn()} />);
}

const NOTE = "1 left out: no salary for April 2026. Their salary starts later, so there is nothing to do.";

describe("Run Payroll > Employees: who is left out", () => {
  it("shows someone whose salary starts later as a plain note with the date, never as a missing CTC", () => {
    show({ salary_starts_later: [employee("E2", { salary_starts_on: "2026-08-03" })] });
    expect(screen.getByText(NOTE)).toBeTruthy();
    expect(screen.queryByText(/no CTC configured/)).toBeNull();
    expect(document.querySelector(".alert-warn")).toBeNull();
    expect(screen.queryByText(/Person E2/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show" }));
    expect(screen.getByText(/Person E2 \(E2\) · Salary starts 03-08-2026/)).toBeTruthy();
    expect((screen.getByRole("button", { name: /Continue/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("still warns about someone with no salary at all, separately", () => {
    show({ salary_starts_later: [employee("E2", { salary_starts_on: "2026-08-03" })], without_ctc: [employee("E3")] });
    expect(screen.getByText(NOTE)).toBeTruthy();
    expect(document.querySelector(".alert-warn")?.textContent).toContain("1 not included — no CTC configured.");
  });

  it("names somebody whose account is disabled, apart from the ones without a salary", () => {
    show({ account_disabled: [employee("E4")], without_ctc: [employee("E3")] });
    const [disabled, withoutCtc] = Array.from(document.querySelectorAll(".alert-warn"));
    expect(disabled.textContent).toContain("1 left out: their account is disabled. Enable it in the Employee Directory to pay them.");
    expect(withoutCtc.textContent).toContain("no CTC configured");
    fireEvent.click(within(disabled as HTMLElement).getByRole("button", { name: "Show" }));
    expect(disabled.textContent).toContain("Person E4 (E4)");
    expect(screen.queryByRole("checkbox", { name: /Person E4/ })).toBeNull();
  });

  it("finds someone left out by searching for them", () => {
    show({ salary_starts_later: [employee("E2", { salary_starts_on: "2026-08-03" })], without_ctc: [employee("E3")] });
    fireEvent.change(screen.getByLabelText("Search employees"), { target: { value: "person e2" } });
    expect(screen.getByText(/Person E2 \(E2\)/)).toBeTruthy();
    expect(screen.queryByText(/Person E3/)).toBeNull();
  });

  it("works with a server that does not send the new list yet", () => {
    show({ without_ctc: [employee("E3")] });
    expect(screen.queryByText(/Their salary starts later/)).toBeNull();
    expect(screen.queryByText(/account is disabled/)).toBeNull();
    expect(screen.getByText(/1 not included/)).toBeTruthy();
  });
});
