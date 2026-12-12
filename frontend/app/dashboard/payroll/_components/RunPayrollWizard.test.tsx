// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { PayrollCycle } from "@/types/payroll";

// The wizard is real; each step is a stub that shows what it was given, so this checks the flow, not the steps.
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")) }));
const responses = new Map<string, unknown>();
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => ({ data: url ? responses.get(url) ?? null : null, loading: false, error: null, refetch: vi.fn() }),
}));
vi.mock("./PayrollPeriodStep", () => ({
  default: ({ onNext }: { onNext: (id: string) => void }) => <button type="button" onClick={() => onNext("cycle-1")}>create run</button>,
}));
vi.mock("./PayrollEmployeesStep", () => ({ default: () => <div data-testid="employees-step" /> }));
vi.mock("./EarningsDeductionsStep", () => ({
  default: ({ isAttendanceBased }: { isAttendanceBased?: boolean }) => <div data-testid="earnings-step">{`attendance:${String(isAttendanceBased)}`}</div>,
}));
vi.mock("./ReimbBonusesStep", () => ({ default: () => null }));
vi.mock("./CalculationStep", () => ({ default: () => null }));
vi.mock("./ValidationStep", () => ({ default: () => null }));
vi.mock("./CommitteeApprovalStep", () => ({ default: () => null }));
vi.mock("./PayslipsStep", () => ({ default: () => null }));
vi.mock("./BankTransferStep", () => ({ default: () => null }));

import RunPayrollWizard from "./RunPayrollWizard";

afterEach(() => { cleanup(); responses.clear(); });

function cycle(overrides: Partial<PayrollCycle>): PayrollCycle {
  return {
    id: "cycle-1", cycle_start: "2026-12-01", cycle_end: "2026-12-31", pay_date: "2027-01-05", status: "attendance_approved",
    payroll_method: "without_attendance", branch: null, branch_name: "Branch A", ...overrides,
  } as PayrollCycle;   // only the fields the wizard reads; the rest of the server's shape is irrelevant to this flow
}

function serve(run: PayrollCycle) {
  responses.set(API.payroll.settings, { enable_reimbursements: false, enable_bonuses: false, committee_approval_enabled: false });
  responses.set(API.payroll.cycle(run.id), run);
}

describe("Run Payroll wizard", () => {
  it("has no Approval stage and goes from Period Setup straight to Employees, with no attendance gate", () => {
    serve(cycle({}));
    render(<RunPayrollWizard onCancel={vi.fn()} />);
    for (const stage of ["Period Setup", "Employees", "Earn. & Deduct.", "Calculation", "Validation", "Payslips", "Mark as Paid"]) {
      expect(screen.getByText(stage)).toBeTruthy();
    }
    expect(screen.queryByText("Approval")).toBeNull();
    expect(screen.getByText("Step 1 of 7 — Period Setup")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "create run" }));
    expect(screen.getByTestId("employees-step")).toBeTruthy();
    expect(screen.getByText("Step 2 of 7 — Employees")).toBeTruthy();
    expect(screen.queryByText("Attendance Approval Gate")).toBeNull();
  });

  it("resumes a run created before this change, still waiting for attendance sign-off, at Employees", () => {
    for (const status of ["draft", "attendance_pending"]) {
      serve(cycle({ status, payroll_method: "attendance_based" }));
      render(<RunPayrollWizard onCancel={vi.fn()} initialCycleId="cycle-1" initialStatus={status} />);
      expect(screen.getByTestId("employees-step")).toBeTruthy();
      expect(screen.queryByText("Approval")).toBeNull();
      cleanup();
    }
  });

  it("tells Earn. & Deduct. a new run has no loss of pay, and an open historical run still does", () => {
    serve(cycle({ status: "payslips_generated" }));
    render(<RunPayrollWizard onCancel={vi.fn()} initialCycleId="cycle-1" initialStatus="payslips_generated" />);
    expect(screen.getByTestId("earnings-step").textContent).toBe("attendance:false");
    cleanup();

    serve(cycle({ status: "payslips_generated", payroll_method: "attendance_based" }));
    render(<RunPayrollWizard onCancel={vi.fn()} initialCycleId="cycle-1" initialStatus="payslips_generated" />);
    expect(screen.getByTestId("earnings-step").textContent).toBe("attendance:true");
  });
});
