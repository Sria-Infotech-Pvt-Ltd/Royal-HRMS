import type { PayslipDayBreakdown } from "@/lib/payslipLayout";

export type PayslipTemplate = "standard" | "wage_slip" | "tabular";
/** Divisor of the per-day salary for LOP (Payroll Config → Branch Config). */
export type SalaryDaysBasis = "working_days" | "calendar_days" | "fixed_30" | "scheduled_days";
export const SALARY_DAYS_BASIS_LABELS: Record<SalaryDaysBasis, string> = {
  working_days: "Working days",
  calendar_days: "Calendar days",
  fixed_30: "Fixed 30 days",
  scheduled_days: "Scheduled working days",
};

/** Weekdays a branch can exclude from its Calendar days salary days (non-payable), in week order. */
export const SALARY_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"] as const;
export type SalaryWeekday = (typeof SALARY_WEEKDAYS)[number];

/** "Acknowledged (deemed)" for a system acknowledgement, "Acknowledged" for the employee's; null otherwise. */
export function acknowledgementLabel(p: { status: string; acknowledgement_source?: string | null }): string | null {
  if (p.status !== "acknowledged") return null;
  return p.acknowledgement_source === "deemed" ? "Acknowledged (deemed)" : "Acknowledged";
}

/** Hours of the payslip's query window (sent → deadline), e.g. 24; null when unknown. */
export function queryWindowHours(p: { sent_at?: string | null; query_deadline?: string | null }): number | null {
  if (!p.sent_at || !p.query_deadline) return null;
  const h = Math.round((new Date(p.query_deadline).getTime() - new Date(p.sent_at).getTime()) / 3_600_000);
  return h > 0 ? h : null;
}

/** Salary month of a payroll period (the month of its end date), e.g. "November 2026". */
export function salaryMonthLabel(cycleEnd: string): string {
  const [y, m] = cycleEnd.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleString("en-IN", { month: "long", year: "numeric" });
}

/** Dashboard heading: the salary month(s) of the current branch cycles, oldest first ("" when none). */
export function payrollPeriodsLabel(cycleEnds: (string | null | undefined)[]): string {
  const months = [...new Set(cycleEnds.filter((d): d is string => !!d).map(d => d.slice(0, 7)))].sort();
  return months.map(m => salaryMonthLabel(`${m}-01`)).join(", ");
}

/** "Saturday, Sunday" — the excluded weekdays as saved, in week order; "" when none. */
export function excludedWeekdaysLabel(days: readonly string[] | null | undefined): string {
  const set = new Set(days ?? []);
  return SALARY_WEEKDAYS.filter(d => set.has(d)).map(d => d[0].toUpperCase() + d.slice(1)).join(", ");
}

/** How LOP / days outside employment reduce salary (Branch Config). */
export type ProrationMethod = "gross_lop" | "component_earned";
export const PRORATION_METHOD_LABELS: Record<ProrationMethod, string> = {
  gross_lop: "Gross-based LOP deduction",
  component_earned: "Component-wise earned salary",
};
/** Rounding of each earned component (component-wise earned salary only). */
export type EarnedRounding = "none" | "nearest" | "up" | "down";
export const EARNED_ROUNDING_LABELS: Record<EarnedRounding, string> = {
  none: "No rounding (paise)",
  nearest: "Nearest rupee",
  up: "Round up to the rupee",
  down: "Round down to the rupee",
};

/** PF wages: the monthly amounts (default) or the amounts earned for the pay days (Branch Config). */
export type PfWagesOn = "monthly" | "earned";
export const PF_WAGES_ON_LABELS: Record<PfWagesOn, string> = {
  monthly: "Monthly wages",
  earned: "Earned wages (for the pay days)",
};

/** One component of a payslip: monthly amount and the amount earned for the pay days. */
export interface EarnedComponent {
  name: string;
  role: string;
  monthly: string;
  earned: string;
  prorate: boolean;
}

export type AutoCycleMode = "" | "company" | "branch";
export const AUTO_CYCLE_MODE_LABELS: Record<AutoCycleMode, string> = {
  "": "Off",
  company: "Company-wide cycle",
  branch: "One cycle per branch",
};

export interface PayrollSettings {
  id: string;
  cycle_start_day: number;
  cycle_end_day: number;
  pay_day: number;
  approval_levels: "L1" | "L1_L2";
  employee_query_window_hours: number;
  /** Deemed acknowledgement after the query window (off by default). */
  deemed_ack_enabled?: boolean;
  /** When it was switched on — only payslips sent from then are deemed (read-only). */
  deemed_ack_from?: string | null;
  enable_reimbursements: boolean;
  enable_bonuses: boolean;
  /** Automatic payroll cycles: "" = off; created the day after each period ends (no auto publish / pay). */
  auto_cycle_mode: AutoCycleMode;
  /** Cycles starting on/after this date use leave LOP and joining / last-day proration (null = off). */
  lop_rules_from: string | null;
  /** Pre-Payroll Reminder (off by default): N days before the period ends, at the time ("HH:MM:SS"). */
  prepay_reminder_enabled: boolean;
  prepay_reminder_days_before: number;
  prepay_reminder_time: string;
  eps_rate: string;
  edli_rate: string;
  edli_wage_ceiling: string;
  epf_admin_rate: string;
  /** Payslip presentation (calculations are not affected). */
  payslip_template: PayslipTemplate;
  show_uan: boolean;
  mask_uan: boolean;
  show_esic: boolean;
  mask_esic: boolean;
  fixed_deduction_rows: string[];
  payslip_stamp_url: string | null;
  /** Contact line under the Tabular payslip letterhead; a blank phone uses the company phone. */
  payslip_contact_email?: string;
  payslip_contact_phone?: string;
  /** Company default: payslip components switched off (keys of payslip_component_catalog). */
  payslip_hidden?: string[];
  /** Read-only: the payslip components that can be switched off (server list). */
  payslip_component_catalog?: PayslipComponentInfo[];
  created_at: string;
  updated_at: string;
}

/** A payslip component that can be switched off (server: payroll.models.PAYSLIP_COMPONENTS).
 *  kind "show": printed or not; "zero": a row printed as 0, hidden only while its amount is 0. */
export interface PayslipComponentInfo {
  key: string;
  label: string;
  group: string;
  layouts: PayslipTemplate[];
  kind: "show" | "zero";
}

export interface SalaryComponent {
  id: string;
  name: string;
  component_type: "earning" | "deduction" | "allowance";
  calculation_type: "percentage_of_ctc" | "percentage_of_basic" | "fixed";
  /** Which payslip line it fills; payroll finds Basic by this, not by name. */
  role: SalaryComponentRole;
  value: string;
  is_taxable: boolean;
  /** Paid in proportion to pay days under component-wise earned salary (default on). Off = full monthly amount. */
  prorate?: boolean;
  is_active: boolean;
  order: number;
  created_at: string;
  updated_at: string;
}

/** "performance" = Performance Allowance: calculated like Other; identifies the component by configuration. */
export type SalaryComponentRole = "basic" | "hra" | "special_allowance" | "other" | "performance";

/** One component of one employee's salary revision (saved snapshot). */
export interface EmployeeSalaryComponent {
  id: string;
  source_component: string | null;
  name: string;
  component_type: SalaryComponent["component_type"];
  calculation_type: SalaryComponent["calculation_type"];
  role: SalaryComponentRole;
  value: string;
  monthly_amount: string;
  annual_amount: string;
  is_taxable: boolean;
  /** Paid in proportion to pay days under component-wise earned salary. */
  prorate?: boolean;
  is_enabled: boolean;
  order: number;
}

export interface SalaryStructure {
  id: string;
  name: string;
  description: string;
  is_default: boolean;
  is_active: boolean;
  components: SalaryComponent[];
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
  pt_applicable: boolean;
  pt_slabs: { min: number; max: number | null; amount: number }[];
  /** Which gross the PT slab is looked up on: earned (after LOP, default) or monthly (before LOP). */
  pt_wages_on?: "earned" | "monthly";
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
  pf_applicable: boolean;
  pf_employee_rate: string;
  pf_employer_rate: string;
  pf_wage_ceiling: string;
  /** Blank = the company's payslip layout. */
  payslip_template: PayslipTemplate | "";
  /** Client / principal employer printed on this branch's wage slips. */
  principal_employer_name: string;
  /** Payslip components switched off for this branch; null = the company setting. */
  payslip_hidden?: string[] | null;
  salary_days_basis: SalaryDaysBasis;
  /** Calendar days only: non-payable weekdays left out of the salary days (empty = every day). */
  salary_excluded_weekdays?: SalaryWeekday[];
  /** Off: LOP is recorded and shown but not deducted from salary. */
  lop_deduction_enabled: boolean;
  proration_method?: ProrationMethod;
  earned_rounding?: EarnedRounding;
  /** PF on monthly (default) or earned wages, and the rounding of the PF amounts. */
  pf_wages_on?: PfWagesOn;
  pf_rounding?: EarnedRounding;
  /** Withhold the earned Performance Allowance (component role) from Final Payable. Off by default. */
  withhold_performance_allowance?: boolean;
  created_at: string;
  updated_at: string;
}

export interface EmployeeSalaryConfig {
  id: string;
  employee: string;
  employee_name: string;
  employee_id_code: string;
  annual_ctc: string;
  monthly_ctc: string;
  salary_structure: string | null;
  structure_name: string | null;
  /** Structure the components were copied from (display only). */
  template_structure?: string | null;
  template_structure_name?: string | null;
  /** Empty for older revisions, which payroll still calculates from the live structure. */
  components?: EmployeeSalaryComponent[];
  effective_from: string;
  /** null = follow the branch / state policy; false = not deducted for this employee. */
  pf_eligible?: boolean | null;
  esi_eligible?: boolean | null;
  pt_applicable?: boolean | null;
  is_active: boolean;
  /** Who saved the revision (null for revisions saved before this was recorded). */
  created_by_name?: string | null;
  created_at: string;
  updated_at: string;
}

/** A component row as previewed / submitted from Assign CTC. */
export interface SalaryComponentInput {
  source_component: string | null;
  name: string;
  component_type: SalaryComponent["component_type"];
  calculation_type: SalaryComponent["calculation_type"];
  role: SalaryComponentRole;
  value: string;
  order: number;
  is_taxable: boolean;
  prorate?: boolean;
  is_enabled: boolean;
}

export interface SalaryPreviewRow extends SalaryComponentInput {
  monthly_amount: string;
  annual_amount: string;
}

export interface SalaryPreviewTotals {
  annual_ctc: string;
  monthly_ctc: string;
  monthly_earnings: string;
  annual_earnings: string;
  monthly_deductions: string;
  annual_deductions: string;
  annual_difference: string;
}

/** POST /payroll/employee-salary/ with dry_run=true. */
export interface SalaryPreview {
  template_structure: { id: string; name: string } | null;
  components: SalaryPreviewRow[];
  totals: SalaryPreviewTotals;
  warnings: string[];
  previous: null | {
    id: string;
    annual_ctc: string;
    effective_from: string;
    structure_name: string | null;
    is_snapshot: boolean;
    components: SalaryPreviewRow[];
    totals: SalaryPreviewTotals;
  };
}

export interface ProcessPayrollResult {
  payslip_count: number;
  skipped: string[];
  /** Employees whose payslip came to ₹0 gross and net although a CTC is set. */
  zero_gross?: string[];
  /** Employees whose deductions exceed earnings (Net Pay below ₹0) — blocked from dispatch / transfer / paid. */
  negative_net?: string[];
}

export interface EligibleEmployee {
  id: string;
  employee_id: string;
  full_name: string;
  department: string;
  designation: string;
}

/** An eligible employee without a payslip in the cycle, and why (eligible-employees API). */
export interface SalaryIssue {
  id: string;
  employee_id: string;
  full_name: string;
  reason: "not_assigned" | "effective_after_cycle" | "no_structure" | "recompute_needed" | "salary_changed"
    | "days_basis_changed"
    // Joining / separation dates (LOP & proration rules); effective_from carries the date.
    | "joins_after_cycle" | "left_before_cycle" | "final_settlement_review" | "invalid_employment_dates"
    | "joining_date_missing" | "separation_pending" | "final_month" | "joined_mid_cycle";
  effective_from: string | null;
}

export interface PayrollCycle {
  id: string;
  /** Readable reference, e.g. HYD-NOV-2026 (computed by the server; `id` stays the identifier). */
  reference?: string;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  status: string;
  branch: string | null;
  branch_name: string | null;
  created_by: string;
  created_by_name: string;
  l1_approver_name: string | null;
  l2_approver_name: string | null;
  attendance_l1_approved_at: string | null;
  attendance_l2_approved_at: string | null;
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

// GET /payroll/cycles/<id>/salary-transfer/status/ — dual-confirmation
// readiness for Mark as Paid (see backend SalaryTransferStatusView).
/** A payslip holding the salary transfer (the transfer stays all-or-nothing). */
export interface BlockedPayslip {
  payslip_id: string; employee_code: string; employee_name: string; status: string;
  reason: "open_query" | "not_acknowledged"; query_deadline: string | null;
}

export interface SalaryTransferStatus {
  employee_side_ready: boolean;
  reason: string;
  blocked_payslips?: BlockedPayslip[];
  batch_status: "pending" | "confirmed" | "cancelled" | null;
  confirmed_at: string | null;
  confirmed_by: string | null;
  item_count: number;
}

export interface ManagerApproval {
  id: string;
  cycle: string;
  /** Null when no approver could be found (blocked until reassigned). */
  manager: string | null;
  manager_name: string | null;
  manager_email: string | null;
  /** Rule-based cycles: employees this sign-off covers (null = the manager's reportees). */
  employee_count?: number | null;
  manager_active?: boolean;
  reassigned_from_name?: string | null;
  approved_at: string | null;
  self_approved_at: string | null;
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
  approval?: PayrollApprovalInfo;
}

/** Approval details of a cycle; mode "configured" = created from a Payroll Attendance approval rule. */
export interface PayrollApprovalInfo {
  mode: "configured" | "legacy";
  l1_type: "reporting_manager" | "role" | "employee" | null;
  l1_condition: "all" | "any";
  l1_blocked: { id: string; employee_count: number; reason: string }[];
  l2_only_employee_count?: number;
  l2_required: boolean;
  l2_type: "branch_admin" | "role" | "employee" | null;
  l2_approvers: { id: string; name: string }[];
  l2_blocked: boolean;
  current_user_can_l2: boolean;
  can_reassign: boolean;
}

/** GET /payroll/access-scopes/me/ */
export interface PayrollScope {
  scope: "own" | "selected" | "all";
  company_wide: boolean;
  branches: { id: string; branch_name: string; branch_code: string }[];
}

export interface PayslipAdjustmentItem {
  type: "addition" | "deduction" | "arrear";
  label: string;
  amount: string;
}

export interface PayslipCompanyHeader {
  company_name: string;
  address: string;
  city: string;
  state: string;
  pin_code: string;
  cin: string;
}

export interface EmployeePayslip {
  id: string;
  cycle: string;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  employee: string;
  employee_name: string;
  employee_id_code: string;
  department: string;
  designation: string;
  branch: string;
  /** Older payslip without saved details: department / designation (and a company-wide run's branch) are current. */
  identity_is_current?: boolean;
  /** Details as printed (saved at processing; live for older payslips). */
  principal_employer_name: string;
  company_header: PayslipCompanyHeader | null;
  payslip_template: PayslipTemplate;
  /** Salary Days Basis and LOP divisor saved when the payslip was computed. */
  salary_days_basis?: SalaryDaysBasis;
  salary_days?: number;
  lop_deduction_enabled?: boolean;
  /** Payroll days under the saved Salary Days Basis (display only). */
  day_breakdown?: PayslipDayBreakdown | null;
  /** Masked / hidden by the server per Payroll Settings → Payslip. */
  uan_display: string | null;
  esic_display: string | null;
  fixed_deduction_rows: string[];
  stamp_url: string | null;
  /** Tabular layout only (null otherwise): PAN, date of joining and the contact line. */
  pan_number?: string | null;
  account_number_display?: string | null;
  bank_name?: string | null;
  date_of_joining?: string | null;
  payslip_contact?: { email: string; phone: string } | null;
  /** Payslip components switched off for this payslip (branch setting, else company). */
  payslip_hidden?: string[];
  salary_structure: string | null;
  structure_name: string | null;
  annual_ctc: string;
  monthly_ctc: string;
  basic: string;
  hra: string;
  special_allowance: string;
  other_earnings: Record<string, number>;
  /** Deduction-type salary components (included in total_deductions). */
  other_deductions?: Record<string, number>;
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
  adjustments_earning: string;
  adjustments_deduction: string;
  /** One-time adjustments behind the totals (empty on payslips processed before this was saved). */
  adjustment_items: PayslipAdjustmentItem[];
  total_deductions: string;
  net_pay: string;
  /** Saved at processing (null on older payslips). Component-wise branches: earned amounts make up gross. */
  earned_components?: EarnedComponent[];
  monthly_gross?: string | null;
  earned_gross?: string | null;
  /** Earned gross + employer PF / ESI / LWF (additions, bonus and reimbursements excluded). */
  earned_ctc?: string | null;
  final_payable?: string | null;
  /** Performance Allowance withheld from / released into Final Payable (null on older payslips). */
  pa_withheld?: string | null;
  pa_released?: string | null;
  /** Performance Allowance balance after this payslip (finalised months + this one). */
  pa_outstanding?: string | null;
  /** Amount paid: Final Payable, or Net Pay on payslips from before it existed. */
  amount_payable?: string;
  proration_method?: ProrationMethod;
  status: "draft" | "sent" | "acknowledged" | "queried" | "resolved" | "paid";
  payslip_pdf: string | null;
  sent_at: string | null;
  query_deadline: string | null;
  /** When and by whom the payslip was acknowledged: the employee, or "deemed" by the system. */
  acknowledged_at?: string | null;
  acknowledgement_source?: "employee" | "deemed" | "";
  paid_at: string | null;
  open_query_count: number;
  created_at: string;
  updated_at: string;
}

export interface PayslipQuery {
  id: string;
  payslip: string;
  raised_by: string;
  raised_by_name: string;
  description: string;
  status: "open" | "resolved";
  resolved_by: string | null;
  resolved_by_name: string | null;
  resolution_note: string;
  /** Read-only context added for list screens. */
  employee_id_code?: string | null;
  cycle_start?: string | null;
  resolved_at?: string | null;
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
