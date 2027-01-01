import type { PayslipCalculationDetails } from "./payrollCtc";

export interface PayrollSettings {
  id: string;
  cycle_start_day: number;
  cycle_end_day: number;
  pay_day: number;
  approval_levels: "L1" | "L1_L2";
  employee_query_window_hours: number;
  default_working_days_per_month: number;
  enable_reimbursements: boolean;
  enable_bonuses: boolean;
  /** Calculated payroll needs payroll committee approval before payslips are dispatched. Only a settings admin may change it. */
  committee_approval_enabled: boolean;
  committee_l1_required_approvals: number;
  /** Whoever created or calculated a payroll cannot also confirm its salary transfer or mark it paid. Only a settings admin may change it. */
  separate_payroll_release_required: boolean;
  basic_pay_visible_lines: string[];
  eps_rate: string;
  edli_rate: string;
  /** Read-only: the engine uses the dated statutory EDLI ceiling. */
  edli_wage_ceiling: string;
  epf_admin_rate: string;
  gratuity_rate: string;
  /** The newest EPS (pension) wage ceiling revision, separate from the PF wage ceiling. Only a settings admin may change it. */
  eps_wage_ceiling: string;
  /** ISO date the newest EPS wage ceiling applies from; a change must start after the last released payroll. */
  eps_wage_ceiling_from: string;
  created_at: string;
  updated_at: string;
}

export interface SalaryComponent {
  id: string;
  code: string;
  name: string;
  component_type: "earning" | "deduction" | "allowance";
  calculation_type:
    | "percentage_of_ctc"
    | "percentage_of_basic"
    | "percentage_of_basic_plus_da"
    | "fixed"
    | "balance_to_ctc"
    | "metro_hra_of_basic"
    | "fixed_annual"
    | "percentage_of_gross";
  value: string;
  is_taxable: boolean;
  is_active: boolean;
  order: number;
  /** Statutory wages (PF, gratuity): "" = by the component's name (HRA, conveyance, overtime... excluded). */
  wage_treatment?: "" | "wages" | "excluded";
  effective_from: string;
  reset_override: boolean;
  affected_employee_count: number;
  created_at: string;
  updated_at: string;
}

export interface CompanyAllowance {
  id: string;
  code: string;
  name: string;
  payslip_label: string;
  is_taxable: boolean;
  is_active: boolean;
  display_order: number;
  created_at: string;
  updated_at: string;
}

export interface SalaryStructure {
  id: string;
  name: string;
  description: string;
  is_default: boolean;
  is_active: boolean;
  components: SalaryComponent[];
  /** Last day of payroll already sent to employees or paid (null: none yet). A change may be dated before it, but
   * those payslips stay as issued, so the page warns. Detail only. */
  released_payroll_until?: string | null;
  /** Suggested date for a change: the start of the next payroll cycle. Detail only. */
  next_cycle_start?: string;
  created_at: string;
  updated_at: string;
}

export interface SalaryStructureListItem {
  id: string;
  name: string;
  description: string;
  is_default: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface StatutoryConfig {
  id: string;
  state: string;
  state_name: string;
  state_code: string;
  /** Company rule: full-month gross at or below this gets no PF, ESI, PT or LWF (either share). "0.00" = off. */
  deduction_free_gross_limit: string;
  pt_applicable: boolean;
  pt_slabs: { min: number; max: number | null; amount: number }[];
  esi_applicable: boolean;
  esi_wage_ceiling: string;
  esi_employee_rate: string;
  esi_employer_rate: string;
  esi_daily_wage_exemption_threshold: string;
  lwf_applicable: boolean;
  lwf_employee_amount: string;
  lwf_employer_amount: string;
  lwf_frequency: "monthly" | "halfyearly" | "annual";
  lwf_due_months: number[];
  created_at: string;
  updated_at: string;
}

export interface BranchPayrollConfig {
  id: string;
  branch: string;
  branch_name: string;
  branch_state: string;
  salary_structure: string | null;
  structure_name: string | null;
  resolved_salary_structure: string | null;
  pf_applicable: boolean;
  /** PF values are read-only here: they change through the company code PF endpoint (API.payroll.companyCodePf). */
  pf_applicability: "inherit" | "applicable" | "exempt";
  pf_employee_rate: string | null;
  pf_employer_rate: string | null;
  pf_contribution_basis: "" | "statutory" | "higher_wages";
  pf_wage_ceiling: string | null;
  pf_effective_from: string | null;
  override_reason: string;
  created_at: string;
  updated_at: string;
}

export type CtcRevisionReason = "initial" | "promotion" | "increment" | "market_correction" | "correction" | "other";

export interface EmployeeSalaryConfig {
  id: string;
  employee: string;
  employee_name: string;
  employee_id_code: string;
  annual_ctc: string;
  monthly_ctc: string;
  salary_structure: string | null;
  /** The structure actually used for this record — the assigned one, else the branch or company default. */
  resolved_salary_structure: string | null;
  structure_name: string | null;
  effective_from: string;
  reason: CtcRevisionReason | "";
  reason_display: string;
  reason_note: string;
  // The specific PromotionRecord (if any) this CTC revision was for — see
  // EmployeeSalaryConfig.linked_promotion's own docstring for why this
  // exists (dates alone can't reliably say "this raise was for that
  // promotion").
  linked_promotion: string | null;
  linked_promotion_designation: string | null;
  linked_promotion_effective_date: string | null;
  // Pay-scale details HR records with the CTC (the Basic pay dialog). The monthly breakup is derived
  // from annual_ctc + these; only deliberate overrides are stored.
  pay_scale_group: string;
  pay_scale_level: string;
  basic_percent: number;
  earnings_override: Record<string, number>;
  /** Part of annual_ctc paid as variable pay: never spread into monthly pay. */
  annual_variable_pay: string;
  /** The employee's own tax-regime election (read-only here). */
  employee_tax_regime: "old" | "new" | "";
  /** The latest record, not "in force today": see state. */
  is_active: boolean;
  is_historical_correction: boolean;
  /** Last day in force; null while no later record exists (salary history only). */
  effective_to: string | null;
  state: "current" | "scheduled" | "past" | "replaced";
  created_by_name: string | null;
  modified_by_name: string | null;
  /** A past salary the viewer may delete (salary history only). The server still refuses one that was paid on. */
  can_delete?: boolean;
  /** There is no salary before it: once it is deleted, none is left for its dates. */
  delete_leaves_no_salary?: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProcessPayrollResult {
  payslip_count: number;
  skipped: string[];
}

export interface EligibleEmployee {
  id: string;
  employee_id: string;
  full_name: string;
  department: string;
  designation: string;
  /** Company Code (branch) name. */
  branch: string;
  /** The CTC payroll calculates from; only on employees in `results`. */
  annual_ctc?: string;
  /** The day their first salary starts (YYYY-MM-DD); only on employees in `salary_starts_later`. */
  salary_starts_on?: string;
}

/** GET payroll/cycles/<id>/eligible-employees/: `results` are the employees with a CTC in force by the cycle end, the
 *  only people a run can pay. The rest are left out: `salary_starts_later` have no salary for this month yet (nothing to
 *  do), `without_ctc` have no salary at all (HR must set one), `account_disabled` have their account switched off in the
 *  Employee Directory (HR enables it to pay them). The first and the last are absent on an older server. */
export interface EligibleEmployeesResponse {
  results: EligibleEmployee[];
  count: number;
  salary_starts_later?: EligibleEmployee[];
  without_ctc: EligibleEmployee[];
  account_disabled?: EligibleEmployee[];
}

/** The Run Payroll wizard's employee choice: the employee codes to calculate, out of `total` with a CTC. */
export interface PayrollEmployeeSelection {
  codes: ReadonlySet<string>;
  total: number;
}

/** How a payroll run's pay was calculated (PayrollCycle.payroll_method, set only by the server). Every new run is
 *  "without_attendance": pay from Salary Setup, no loss of pay. "attendance_based" marks history: runs calculated with
 *  attendance loss of pay before December 2026, shown as they were (lib/payrollMethod). */
export type PayrollMethod = "attendance_based" | "without_attendance";

export interface PayrollCycle {
  id: string;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  status: string;
  /** Set by the server; absent means attendance free. */
  payroll_method?: PayrollMethod;
  branch: string | null;
  branch_name: string | null;
  created_by: string;
  created_by_name: string;
  l1_approver_name: string | null;
  l2_approver_name: string | null;
  attendance_l1_approved_at: string | null;
  attendance_l2_approved_at: string | null;
  processed_by_name: string | null;
  processed_at: string | null;
  /** Set when the payroll committee approved the current calculation; cleared by every recalculation. */
  committee_l1_approved_at: string | null;
  query_window_closes_at: string | null;
  paid_at: string | null;
  cancelled_at: string | null;
  cancelled_by: string | null;
  cancelled_by_name: string | null;
  cancellation_reason: string;
  notes: string;
  payslip_count: number;
  created_at: string;
  updated_at: string;
}

export interface ManagerApproval {
  id: string;
  cycle: string;
  manager: string;
  manager_name: string;
  manager_email: string;
  approved_at: string | null;
  self_approved_at: string | null;
  /** Set when a super admin signed this row for the manager (backend apps/payroll/attendance_override.py); `note` is then their reason. */
  approved_on_behalf_by_name?: string | null;
  note: string;
  created_at: string;
  updated_at: string;
}

export interface ManagerApprovalStatus {
  approvals: ManagerApproval[];
  approved_count: number;
  total_count: number;
  all_approved: boolean;
  current_user_pending: boolean;
}

/** One cycle of GET payroll/cycles/pending-approval/ (the fields the Approvals overview counts with). */
export interface PendingSignoffCycle {
  id: string;
  /** The signed-in person can act on it now: their own sign-off is open, or, for HR, the cycle is waiting on HR. */
  awaits_me: boolean;
}

export interface EmployeePayslip {
  id: string;
  cycle: string;
  /** How its run was calculated: attendance figures (LOP, paid days) apply only to a historical attendance-based run. */
  payroll_method?: PayrollMethod;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  employee: string;
  employee_name: string;
  employee_id_code: string;
  department: string;
  branch: string;
  salary_structure: string | null;
  structure_name: string | null;
  annual_ctc: string;
  monthly_ctc: string;
  basic: string;
  hra: string;
  special_allowance: string;
  other_earnings: Record<string, number>;
  reimbursements: string;
  bonus: string;
  bonus_breakdown: BonusEntry[];
  gross_earnings: string;
  total_working_days: number;
  lop_days: string;
  lop_deduction: string;
  pf_employee: string;
  pf_employer: string;
  esi_employee: string;
  esi_employer: string;
  pt_deduction: string;
  lwf_employee: string;
  lwf_employer: string;
  income_tax: string;
  adjustments_earning: string;
  adjustments_deduction: string;
  other_deductions?: Record<string, number>;
  total_deductions: string;
  net_pay: string;
  // Written by the payroll engine (empty / null on payslips calculated before it).
  pf_wage_base: string | null;
  vpf_employee: string;
  pf_eps_employer: string;
  pf_epf_employer: string;
  edli_employer: string;
  pf_admin_employer: string;
  gratuity_provision: string;
  employer_contributions_total: string;
  statutory_wages: string | null;
  calculation_details: PayslipCalculationDetails | Record<string, never>;
  calculation_version: string;
  is_outdated: boolean;
  outdated_reason: string;
  status: "draft" | "sent" | "acknowledged" | "queried" | "resolved" | "paid";
  payslip_pdf: string | null;
  sent_at: string | null;
  query_deadline: string | null;
  paid_at: string | null;
  open_query_count: number;
  created_at: string;
  updated_at: string;
  /** Only on a cycle's payslip list (the Payslips step); null until the payslip is dispatched. */
  email_status?: PayslipEmailStatus | null;
  /** The mail server's reason, when the email failed. */
  email_error?: string;
  email_attempted_at?: string | null;
}

/** Whether a dispatched payslip's email went out: sent, refused by the mail server, still going out, never tried
 *  (to be resent), the employee has no email address, or skipped (dispatched while payslip emails were switched off:
 *  never sent, and never sent later). */
export type PayslipEmailStatus = "sent" | "failed" | "sending" | "not_sent" | "no_email" | "skipped";

/** A cycle's dispatched payslips counted per email status, with the mail server's reason for the latest refusal. */
export interface PayslipEmailSummary {
  sent: number;
  failed: number;
  sending: number;
  not_sent: number;
  no_email: number;
  skipped: number;
  latest_error: string;
}

export interface PayslipQuery {
  id: string;
  payslip: string;
  raised_by: string;
  raised_by_name: string;
  /** Context for whoever answers: whose payslip, which period, its net pay and where it stands. */
  employee_id_code: string;
  branch_name: string | null;
  cycle_start: string;
  cycle_end: string;
  net_pay: string;
  payslip_status: EmployeePayslip["status"];
  query_deadline: string | null;
  description: string;
  status: "open" | "resolved";
  resolved_by: string | null;
  resolved_by_name: string | null;
  resolution_note: string;
  created_at: string;
  updated_at: string;
}

export interface BonusEntry {
  type: string;
  amount: string;
  note: string;
}

export interface ExpenseItem {
  id: string;
  title: string;
  category: string;
  amount: string;
  expense_date: string;
  already_included: boolean;
}

export interface EmployeeExpenseSummary {
  payslip_id: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  current_reimbursements: string;
  expenses: ExpenseItem[];
}

export interface ReferralBonusItem {
  id: string;
  bonus_amount: string;
  candidate_name: string;
}

export interface EmployeeReferralSummary {
  payslip_id: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  referral_bonuses: ReferralBonusItem[];
}
