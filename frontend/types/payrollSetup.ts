// Payroll setup (new engine) API shapes: salary components, structures, assignments, payroll periods, tax slabs.
// Amounts arrive as decimal strings (never floats) and are sent back the same way.

export type ComponentType = "earning" | "deduction" | "statutory" | "employer_contribution" | "reimbursement" | "benefit" | "informational";
export type CalculationMethod = "fixed" | "formula" | "percentage" | "input" | "system" | "slab";

export interface SalaryComponent {
  id: string;
  abbreviation: string;
  name: string;
  payslip_label: string;
  description: string;
  type: ComponentType;
  calculation_method: CalculationMethod;
  formula: string;
  condition: string;
  default_amount: string | null;
  amount_based_on_formula: boolean;
  depends_on_payment_days: boolean;
  is_tax_applicable: boolean;
  is_statistical: boolean;
  variable_based_on_taxable_salary: boolean;
  rounding_mode: "none" | "round" | "ceiling" | "floor";
  round_to_nearest_integer: boolean;
  gl_account_code: string;
  display_order: number;
  is_active: boolean;
}

export interface StructureRow {
  id?: string;
  abbreviation: string;
  formula: string;
  condition: string;
  amount: string | null;
  sequence: number;
}

export type StructureStatus = "draft" | "published" | "retired";
export type PayrollFrequency = "monthly" | "biweekly" | "weekly" | "fortnightly" | "daily";

export interface SalaryStructure {
  id: string;
  code: string;
  name: string;
  description: string;
  payroll_frequency: PayrollFrequency;
  version: number;
  status: StructureStatus;
  status_label: string;
  copied_from_code: string | null;
  submitted_at: string | null;
  cancelled_at: string | null;
  rows: StructureRow[];
}

export type AssignmentStatus = "draft" | "submitted" | "cancelled";

export interface StructureAssignment {
  id: string;
  employee: string;
  employee_code: string;
  employee_name: string;
  pay_structure: string | null;
  structure_code: string | null;
  from_date: string;
  annual_ctc: string;
  base: string;
  variable: string;
  income_tax_slab: string | null;
  payroll_payable_account: string;
  status: AssignmentStatus;
  status_label: string;
}

export interface PayrollPeriod {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  frequency: PayrollFrequency;
  is_active: boolean;
  sub_periods: { start: string; end: string }[];
}

export interface SlabRow {
  from_amount: string;
  to_amount: string | null;
  percent: string;
  condition: string;
}

export interface TaxCharge {
  name: string;
  percent_of_tax: string;
}

export interface TaxSlab {
  id: string;
  name: string;
  regime: "old" | "new";
  financial_year_start: number;
  effective_from: string | null;
  standard_exemption_amount: string;
  rebate_threshold: string;
  allow_tax_exemption: boolean;
  other_charges: TaxCharge[];
  is_active: boolean;
  slabs: SlabRow[];
  rebate_max: string | null;
  rebate_marginal_relief: boolean;
  surcharge: SurchargeRow[];
  surcharge_marginal_relief: boolean;
}

export interface SurchargeRow {
  from_amount: string;
  percent: string;
}

export interface Paged<T> {
  count: number;
  results: T[];
}

export interface FormulaCheck {
  is_valid: boolean;
  problem: string;
  unknown_names: string[];
}

// ── Phase 2: salary slips (shadow), additional salary, comparison, CTC conversion ──

export interface SlipLine {
  component_code: string;
  label: string;
  group: "earning" | "deduction";
  amount: string;
  default_amount: string;
  additional_amount: string;
  is_statistical: boolean;
}

export type SlipStatus = "draft" | "submitted" | "cancelled" | "withheld";

export interface SalarySlip {
  id: string;
  employee: string;
  employee_code: string;
  employee_name: string;
  period_start: string;
  period_end: string;
  structure_code: string;
  segments: { start: string; end: string; structure: string; payment_days: string }[];
  total_working_days: string;
  payment_days: string;
  leave_without_pay: string;
  absent_days: string;
  gross_pay: string;
  total_deduction: string;
  net_pay: string;
  rounded_total: string;
  net_pay_in_words: string;
  status: SlipStatus;
  status_label: string;
  is_shadow: boolean;
  has_tax_sheet: boolean;
  lines: SlipLine[];
}

export interface AdditionalSalaryItem {
  id: string;
  employee: string;
  employee_code: string;
  employee_name: string;
  component: string;
  component_name: string;
  amount: string;
  payroll_date: string;
  overwrite_existing: boolean;
  reason: string;
  status: "draft" | "submitted" | "cancelled";
  status_label: string;
}

export interface ComparisonRow {
  employee_code: string;
  component: string;
  live: string;
  new: string;
  difference: string;
  flagged: boolean;
  is_tax: boolean;
}

export interface ComparisonReport {
  period: { start: string; end: string };
  tolerance: string;
  rows: ComparisonRow[];
  summary: {
    employees_compared: number; without_new_slip: string[]; differences_flagged: number; employees_with_differences: number;
    tax_differences_flagged: number; employees_with_tax_differences: number;
  };
}

export interface ConversionEntry {
  employee_code: string;
  annual_ctc: string;
  from_date: string;
  base: string;
  assignment_id: string;
  mismatches: number;
  error: string;
  rows: ComparisonRow[];
}

export interface ConversionReport {
  structure: string;
  tolerance: string;
  employees: ConversionEntry[];
  skipped: { employee_code: string; reason: string }[];
}

// ── Payroll entry (bulk run, shadow) ──────────────────────────────────────────
export type EntryStatus = "draft" | "creating" | "slips_created" | "submitted" | "cancelled";

export interface EntrySummary {
  headcount: number;
  total_gross: string;
  total_deductions: string;
  total_net: string;
}

export interface PayrollEntry {
  id: string;
  period_start: string;
  period_end: string;
  posting_date: string;
  filters: Record<string, string>;
  status: EntryStatus;
  status_display: string;
  is_shadow: boolean;
  total_employees: number;
  processed_count: number;
  created_count: number;
  failed_count: number;
  started_at: string | null;
  finished_at: string | null;
  prepared_by_name: string;
  submitted_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string;
  created_at: string;
  /** Present only when the signed-in person holds payroll.view. */
  summary?: EntrySummary;
}

export interface EntryFailure {
  id: string;
  employee_code: string;
  error: string;
  attempts: number;
}

interface ReportCodes { count: number; employee_codes: string[]; blocks_slip: boolean }
interface ReportItems<T> { count: number; items: T[]; blocks_slip: boolean }

export interface PreRunReport {
  employees: number;
  no_assignment: ReportCodes;
  unmarked_attendance: ReportItems<{ employee_code: string; days: number }>;
  pending_leave: ReportItems<{ employee_code: string; count: number }>;
  joiners: ReportCodes;
  leavers: ReportCodes;
  missing_payment_details: { count: number; blocks_slip: boolean };
}

export interface EntryRequest {
  period_start: string;
  period_end: string;
  branch: string;
  department: string;
  designation: string;
}

// ── Income tax inputs (Phase 4) ───────────────────────────────────────────────
export interface PreviousIncome {
  id: string;
  employee_code: string;
  employee_name: string;
  financial_year_start: number;
  income: string;
  tax_deducted: string;
  note: string;
}

export interface TaxProof {
  id: string;
  employee_code: string;
  employee_name: string;
  financial_year_start: number;
  section_code: string;
  declared_amount: string;
  approved_amount: string | null;
  status: "pending" | "approved" | "rejected";
  remarks: string;
}

export interface TaxWindow {
  id: string;
  financial_year_start: number;
  declaration_open_from: string;
  declaration_open_to: string;
  proof_open_from: string;
  proof_open_to: string;
  regime_lock_date: string | null;
  is_active: boolean;
}

export interface TaxSheet {
  regime: "old" | "new";
  financial_year_start: number;
  slab: string;
  remaining_months: number;
  taxable_earnings: string;
  recurring_this_month: string;
  one_off_spread: string;
  one_off_full_tax: string;
  earned_so_far: string;
  previous_employer_income: string;
  previous_employer_tax: string;
  projected_income: string;
  exemptions: Record<string, string>;
  exemptions_total: string;
  exemption_basis: string;
  standard_deduction: string;
  taxable_income: string;
  slab_tax: string;
  rebate: string;
  surcharge: string;
  cess: string;
  annual_tax: string;
  tax_already_deducted: string;
  this_month_tax: string;
}

// ── Opening balances (Phase 4 follow-up) ──────────────────────────────────────
export interface BalanceProblem { employee_code: string; problem: string }

export interface OpeningBatch {
  id: string;
  financial_year_start: number;
  cutover_month: string;
  source: "csv" | "live";
  status: "draft" | "approved" | "cancelled";
  status_display: string;
  file_name: string;
  validation: { errors: BalanceProblem[]; warnings: BalanceProblem[] };
  row_count: number;
  prepared_by_name: string;
  cancel_reason: string;
}

export interface OpeningRow {
  id: string;
  employee_code: string;
  taxable_earnings: string;
  tds_deducted: string;
  exemptions: string;
  previous_employer_income: string;
  previous_employer_tax: string;
}
