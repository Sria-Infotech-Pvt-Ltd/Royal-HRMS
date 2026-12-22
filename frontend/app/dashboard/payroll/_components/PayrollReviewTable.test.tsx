import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import PayrollReviewTable, { PayslipReviewDetail } from "./PayrollReviewTable";
import type { EmployeePayslip } from "@/types/payroll";

// Invented figures only.
const slip = (over: Partial<EmployeePayslip> = {}): EmployeePayslip => ({
  id: "p1", cycle: "c1", cycle_start: "2026-11-01", cycle_end: "2026-11-30", pay_date: "2026-11-30",
  employee: "e1", employee_name: "Employee One", employee_id_code: "IT-01", department: "IT", designation: "",
  branch: "Branch A", principal_employer_name: "", company_header: null, payslip_template: "standard",
  salary_days_basis: "calendar_days", salary_days: 30, lop_deduction_enabled: true,
  day_breakdown: {
    salary_days_basis: "calendar_days", salary_days: "30", working_days: 25, not_employed_days: "0",
    eligible_days: "30", lop_days: "2", lop_deducted: true, paid_days: "28", employment_from: "2026-11-01",
    employment_to: "2026-11-30", lop_split: { attendance_lop_days: "2", leave_lop_days: "0", late_lop_days: "0" },
    attendance: { present: 23, late: 1, half_day: 0, absent: 2, weekly_off: 4, holiday: 1, on_leave: 0,
      incomplete: 0, no_record: 0, paid_leave: "0" },
  },
  uan_display: null, esic_display: null, fixed_deduction_rows: [], stamp_url: null, salary_structure: null,
  structure_name: null, annual_ctc: "300000", monthly_ctc: "25000", basic: "12500.00", hra: "6250.00",
  special_allowance: "6250.00", other_earnings: {}, other_deductions: {}, reimbursements: "0.00", bonus: "0.00",
  bonus_breakdown: [], gross_earnings: "25350.00", total_working_days: 25, lop_days: "2", lop_deduction: "1666.67",
  pf_employee: "1500.00", pf_employer: "1500.00", esi_employee: "0.00", esi_employer: "0.00", pt_deduction: "200.00",
  lwf_employee: "0.00", lwf_employer: "0.00", adjustments_earning: "350.00", adjustments_deduction: "0.00",
  adjustment_items: [{ type: "addition", label: "Extra Work Pay", amount: "350.00" }],
  total_deductions: "3366.67", net_pay: "21983.33", status: "draft", payslip_pdf: null, sent_at: null,
  query_deadline: null, paid_at: null, open_query_count: 0, created_at: "", updated_at: "", ...over,
} as EmployeePayslip);

describe("Payroll Run review table", () => {
  it("shows paid days of the saved salary days and the totals row", () => {
    const html = renderToStaticMarkup(<PayrollReviewTable payslips={[slip()]} />);
    expect(html).toContain("Paid days");
    expect(html).toContain("28");
    expect(html).toContain("/ 30");
    expect(html).toContain("Total (1)");
    expect(html).toContain("₹25,350");
    expect(html).toContain("₹21,983.33");
  });

  it("flags a negative net pay", () => {
    const html = renderToStaticMarkup(<PayrollReviewTable payslips={[slip({ net_pay: "-1880.00" })]} />);
    expect(html).toContain("Negative");
  });

  it("detail shows the day breakdown, additions, employer contributions and the net equation", () => {
    const html = renderToStaticMarkup(<PayslipReviewDetail p={slip()} />);
    for (const text of ["Calendar days", "Eligible days", "Weekly offs", "Holidays", "Paid leave", "LOP days",
      "Paid days", "Extra Work Pay (addition)", "Gross earnings", "LOP deduction", "Total deductions",
      "PF (employer)", "Total employer contribution", "₹25,350 − ₹3,366.67 ="]) {
      expect(html).toContain(text);
    }
  });

  it("shows Total PF = employee PF + employer PF in the detail and the Employer columns", () => {
    const p = slip({ pf_employee: "1542.00", pf_employer: "1671.00" });
    expect(renderToStaticMarkup(<PayslipReviewDetail p={p} />)).toContain("Total PF (employee + employer)");
    expect(renderToStaticMarkup(<PayslipReviewDetail p={p} />)).toContain("₹3,213");
    const html = renderToStaticMarkup(<PayrollReviewTable payslips={[p]} />);
    expect(html).not.toContain("Total PF</th>");     // Employer columns are hidden by default
  });

  it("asks for a Recompute when attendance counts were not saved", () => {
    const old = slip();
    const html = renderToStaticMarkup(<PayslipReviewDetail p={{ ...old, day_breakdown: { ...old.day_breakdown!, attendance: null } }} />);
    expect(html).toContain("Recompute this run to show them");
  });
});

describe("Payroll Run review — Phase 2", () => {
  const earned = slip({
    proration_method: "component_earned", lop_deduction: "0.00", monthly_gross: "25000.00", earned_gross: "23333.34",
    earned_ctc: "24833.34", final_payable: "21650.00", amount_payable: "21650.00",
    gross_earnings: "23683.34", total_deductions: "2033.34", net_pay: "21650.00",
    earned_components: [
      { name: "Basic", role: "basic", monthly: "12500.00", earned: "11666.67", prorate: true },
      { name: "HRA", role: "hra", monthly: "6250.00", earned: "5833.33", prorate: true },
      { name: "Special Allowance", role: "special_allowance", monthly: "6250.00", earned: "5833.34", prorate: true },
    ],
  });

  it("detail shows monthly → earned per component and Earned CTC", () => {
    const html = renderToStaticMarkup(<PayslipReviewDetail p={earned} />);
    expect(html).toContain("Earnings (monthly → earned)");
    expect(html).toContain("₹12,500 → ₹11,666.67");
    expect(html).toContain("Earned CTC");
    expect(html).toContain("₹24,833.34");
    expect(html).toContain("Component-wise earned salary");
  });

  it("flags payroll days entered by HR", () => {
    const p = slip();
    const html = renderToStaticMarkup(<PayrollReviewTable payslips={[{ ...p, day_breakdown: {
      ...p.day_breakdown!, lop_source: "manual", attendance_lop_days: "3" } }]} />);
    expect(html).toContain("Manual days");
    const detail = renderToStaticMarkup(<PayslipReviewDetail p={{ ...p, day_breakdown: {
      ...p.day_breakdown!, lop_source: "import", attendance_lop_days: "3" } }} />);
    expect(detail).toContain("Entered in Payroll Days (Excel import)");
    expect(detail).toContain("attendance LOP was 3");
  });

  it("explains a mid-month salary revision", () => {
    const p = slip();
    const split = [
      { from: "2026-11-01", to: "2026-11-15", days: 15, annual_ctc: "240000", monthly_ctc: "20000.00", monthly_gross: "20000.00" },
      { from: "2026-11-16", to: "2026-11-30", days: 15, annual_ctc: "300000", monthly_ctc: "25000.00", monthly_gross: "25000.00" },
    ];
    const html = renderToStaticMarkup(<PayslipReviewDetail p={{ ...p, day_breakdown: { ...p.day_breakdown!, salary_split: split } }} />);
    expect(html).toContain("Salary revised this month");
    expect(html).toContain("15 days at ₹20,000/month");
    expect(html).toContain("15 days at ₹25,000/month");
    expect(renderToStaticMarkup(<PayslipReviewDetail p={p} />)).not.toContain("Salary revised this month");
  });
});
