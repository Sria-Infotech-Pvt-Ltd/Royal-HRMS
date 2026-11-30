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
