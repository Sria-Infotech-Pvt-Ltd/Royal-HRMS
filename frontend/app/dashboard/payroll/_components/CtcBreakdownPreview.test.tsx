// @vitest-environment jsdom
// The Update CTC breakdown follows Payroll Configuration > Basic Pay Editor Fields: unticked employer and deduction rows are
// hidden (and a note says the totals still count them); structure earnings and income tax always show.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import type { CtcPreview, CtcPreviewRow } from "@/types/payrollCtc";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));

import CtcBreakdownPreview from "./CtcBreakdownPreview";

afterEach(cleanup);

const row = (key: string, label: string, monthly: string, extra: Partial<CtcPreviewRow> = {}): CtcPreviewRow =>
  ({ key, label, monthly, annual: String(Number(monthly) * 12), ...extra });

const PREVIEW: CtcPreview = {
  calculation_version: "2026.12",
  period: { start: "2026-12-01", end: "2026-12-31" },
  structure: { id: "s1", name: "Earning", source: "default" },
  summary: {
    annual_ctc: "360000", annual_variable_pay: "0", monthly_ctc: "30000", monthly_fixed_ctc: "30000", annual_fixed_ctc: "360000",
    gross_monthly: "30000", gross_annual: "360000", employee_deductions_monthly: "3000", employee_deductions_annual: "36000",
    employer_contributions_monthly: "4462", employer_contributions_annual: "53544", included_employer_contributions_monthly: "4212",
    net_monthly: "27000", net_annual: "324000", net_is_estimated: true,
  },
  earnings: [row("c1", "Basic", "12000", { code: "1000" }), row("c2", "Special Allowance", "13200", { code: "1400" })],
  employer_contributions: [
    row("pf_eps", "Employer pension (EPS)", "2083", { included_in_ctc: true }),
    row("edli", "EDLI", "125", { included_in_ctc: false }),
    row("pf_admin", "PF admin charges", "125", { included_in_ctc: false }),
  ],
  employee_deductions: [row("pf", "Employee PF", "3000"), row("tds", "Income tax (TDS)", "150", { estimated: true })],
  issues: [],
};

const ALL_BUT_EDLI_AND_ADMIN = ["1000", "1400", "5000", "5010", "5100", "5200", "6000", "6100", "6200"];

describe("CtcBreakdownPreview", () => {
  it("hides the rows switched off in Basic Pay Editor Fields and says the totals still count them", () => {
    render(<CtcBreakdownPreview preview={PREVIEW} loading={false} error={null} visibleLineCodes={ALL_BUT_EDLI_AND_ADMIN} />);
    expect(screen.getByText("Employer pension (EPS)")).toBeTruthy();
    expect(screen.queryByText("EDLI")).toBeNull();
    expect(screen.queryByText("PF admin charges")).toBeNull();
    expect(screen.getByText("Employee PF")).toBeTruthy();
    expect(screen.getByText("Income tax (TDS)")).toBeTruthy();   // not a configurable line: always shown
    expect(screen.getByText("Basic")).toBeTruthy();
    expect(screen.getByText("Rows switched off in Basic Pay Editor Fields are hidden here but still counted in the totals.")).toBeTruthy();
  });

  it("shows every row, without the note, when every line is ticked", () => {
    render(<CtcBreakdownPreview preview={PREVIEW} loading={false} error={null}
      visibleLineCodes={[...ALL_BUT_EDLI_AND_ADMIN, "5300", "5310"]} />);
    expect(screen.getByText("EDLI")).toBeTruthy();
    expect(screen.getByText("PF admin charges")).toBeTruthy();
    expect(screen.queryByText("Rows switched off in Basic Pay Editor Fields are hidden here but still counted in the totals.")).toBeNull();
  });
});
