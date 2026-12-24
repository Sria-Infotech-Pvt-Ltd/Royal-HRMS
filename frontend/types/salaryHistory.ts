/** Salary change preview (backend: services_salary_impact). Amounts are decimal strings, as the API sends them. */

export interface SalaryTimelineRow {
  annual_ctc: string;
  monthly_ctc: string;
  effective_from: string;
  /** null: no later record, so it stays in force. */
  effective_to: string | null;
  is_new: boolean;
}

export interface PeriodFigures {
  gross_earnings: string;
  total_deductions: string;
  employer_contributions_total: string;
  net_pay: string;
}

export interface AffectedPeriod {
  cycle_id: string;
  cycle_start: string;
  cycle_end: string;
  /** draft: calculated, not released; approved: also approved by the committee; released: dispatched or paid. */
  state: "draft" | "approved" | "released";
  has_payslip: boolean;
  can_recompute: boolean;
  /** Net difference of a released period: positive is owed to the employee, negative was overpaid. */
  arrears_amount: string;
  note: string;
  old: PeriodFigures;
  revised: PeriodFigures;
  difference: PeriodFigures;
}

export interface SalaryImpact {
  unchanged: boolean;
  affected_from?: string;
  affected_to?: string | null;
  replaces_record?: boolean;
  timeline: SalaryTimelineRow[];
  periods: AffectedPeriod[];
  /** First day of the next payroll month arrears can still be added to. */
  arrears_month?: string;
}

/** What the reviewer ticked: unreleased payrolls to recompute, released ones to settle in a later month. */
export interface ImpactChoices {
  recompute: string[];
  arrears: string[];
  arrearsMonth: string;
}
