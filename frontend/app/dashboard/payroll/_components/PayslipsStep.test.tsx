// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { EmployeePayslip, PayslipEmailStatus, PayslipEmailSummary } from "@/types/payroll";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")) }));

// What the server answers for each URL the step fetches.
const responses = new Map<string, unknown>();
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string) => ({ data: responses.get(url) ?? null, loading: false, error: null, refetch: vi.fn() }),
}));
const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import PayslipsStep from "./PayslipsStep";

const CYCLE = "cycle-1";
const INTERNAL_DISPATCH = "Payslips processed successfully. Email notifications are temporarily disabled. You can continue to mark this payroll as paid.";

afterEach(() => { cleanup(); responses.clear(); post.mockReset(); });

function payslip(id: string, name: string, status: EmployeePayslip["status"], emailStatus: PayslipEmailStatus | null): EmployeePayslip {
  return {
    id, cycle: CYCLE, cycle_start: "2026-10-25", cycle_end: "2026-11-24", pay_date: "2026-11-30", employee: `user-${id}`,
    employee_name: name, employee_id_code: id, department: "Engineering", branch: "Branch A", salary_structure: null,
    structure_name: null, annual_ctc: "180000.00", monthly_ctc: "15000.00", basic: "7500.00", hra: "3000.00",
    special_allowance: "4500.00", other_earnings: {}, reimbursements: "0.00", bonus: "0.00", bonus_breakdown: [],
    gross_earnings: "15000.00", total_working_days: 26, lop_days: "0.00", lop_deduction: "0.00", pf_employee: "0.00",
    pf_employer: "0.00", esi_employee: "0.00", esi_employer: "0.00", pt_deduction: "0.00", lwf_employee: "0.00",
    lwf_employer: "0.00", total_deductions: "0.00", net_pay: "15000.00", status, payslip_pdf: null,
    sent_at: status === "draft" ? null : "2026-12-11T07:58:00Z", query_deadline: status === "draft" ? null : "2026-12-12T07:58:00Z",
    paid_at: null, open_query_count: 0, created_at: "2026-12-11T07:00:00Z", updated_at: "2026-12-11T07:58:00Z",
    email_status: emailStatus, email_error: "", email_attempted_at: null,
    income_tax: "0.00", adjustments_earning: "0.00", adjustments_deduction: "0.00", pf_wage_base: null, vpf_employee: "0.00",
    pf_eps_employer: "0.00", pf_epf_employer: "0.00", edli_employer: "0.00", pf_admin_employer: "0.00",
    gratuity_provision: "0.00", employer_contributions_total: "0.00", statutory_wages: null, calculation_details: {},
    calculation_version: "", is_outdated: false, outdated_reason: "",
  };
}

function serve(options: { isDispatched: boolean; emailsEnabled: boolean }) {
  const { isDispatched, emailsEnabled } = options;
  const emailStatus: PayslipEmailStatus | null = isDispatched ? "skipped" : null;
  const summary: PayslipEmailSummary = {
    sent: 0, failed: 0, sending: 0, not_sent: 0, no_email: 0, skipped: isDispatched ? 2 : 0, latest_error: "",
  };
  responses.set(API.payroll.cyclePayslips(CYCLE), {
    results: [payslip("EMP1", "Test Employee One", isDispatched ? "sent" : "draft", emailStatus),
      payslip("EMP2", "Test Employee Two", isDispatched ? "sent" : "draft", emailStatus)],
    count: 2, email_summary: summary, payslip_emails_enabled: emailsEnabled,
  });
  responses.set(API.payroll.cycle(CYCLE), {
    id: CYCLE, status: isDispatched ? "query_window_open" : "payslips_generated",
    query_window_closes_at: isDispatched ? "2026-12-12T07:58:00Z" : null,
  });
}

function renderStep() {
  const onNext = vi.fn();
  render(<PayslipsStep cycleId={CYCLE} onNext={onNext} onBack={vi.fn()} />);
  return { onNext, continueButton: screen.getByRole("button", { name: /Continue to Mark as Paid/ }) };
}

describe("PayslipsStep with payslip emails switched off", () => {
  it("keeps Mark as Paid closed until dispatch, and says no email will be sent before dispatching", () => {
    serve({ isDispatched: false, emailsEnabled: false });
    const { continueButton } = renderStep();
    expect(continueButton.hasAttribute("disabled")).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /Dispatch All/ }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.textContent).toContain("Email notifications are temporarily disabled, so no email will be sent.");
    expect(dialog.textContent).not.toContain("This will email payslips");

    fireEvent.click(within(dialog).getByRole("button", { name: /Dispatch All/ }));
    expect(post).toHaveBeenCalledWith(API.payroll.dispatchPayslips(CYCLE));
  });

  it("after an internal dispatch shows it completed without email and lets HR continue to Mark as Paid", () => {
    serve({ isDispatched: true, emailsEnabled: false });
    const { continueButton, onNext } = renderStep();

    expect(screen.getByText("Dispatch Completed")).toBeTruthy();
    expect(screen.getByText(INTERNAL_DISPATCH)).toBeTruthy();
    expect(screen.getAllByText("Dispatched (Internal)")).toHaveLength(2);
    expect(screen.getAllByText("Skipped")).toHaveLength(2);
    expect(screen.getAllByText("Not sent")).toHaveLength(2);   // no email time for an email that was never sent
    expect(screen.queryByText("Emailed")).toBeNull();
    expect(screen.queryByRole("button", { name: /Resend emails/ })).toBeNull();

    expect(continueButton.hasAttribute("disabled")).toBe(false);
    fireEvent.click(continueButton);
    expect(onNext).toHaveBeenCalledTimes(1);
  });
});

describe("PayslipsStep with payslip emails switched on", () => {
  it("still says the payslips will be emailed", () => {
    serve({ isDispatched: false, emailsEnabled: true });
    renderStep();
    fireEvent.click(screen.getByRole("button", { name: /Dispatch All/ }));
    expect(screen.getByRole("alertdialog").textContent).toContain("This will email payslips to all 2 employees in this cycle");
  });
});
