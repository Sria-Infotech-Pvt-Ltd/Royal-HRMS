/** Types of the CTC / PF statutory engine APIs (backend: services_ctc_preview, services_company_code_pf,
 *  services_payroll_validation, services_payslip_totals). Amounts are decimal strings, as the API sends them. */

export type ConfigSource = "system_default" | "company" | "company_code" | "employee" | "statutory";

export interface SourcedValue<T> {
  value: T;
  source: ConfigSource | string;
}

export type PfApplicability = "inherit" | "applicable" | "exempt";
export type PfContributionBasis = "" | "statutory" | "higher_wages";

/** The five values a company code may override; null / "" / "inherit" = use the system default. (Employer PF is always
 *  paid on top of CTC: the old "employer PF included in CTC" override was removed.) */
export interface PfOverride {
  pf_applicability: PfApplicability;
  pf_employee_rate: string | null;
  pf_employer_rate: string | null;
  pf_contribution_basis: PfContributionBasis;
  pf_wage_ceiling: string | null;
}

export interface PfRevision {
  id: string;
  effective_from: string;
  settings: PfOverride;
  reason: string;
  created_by: string | null;
  created_at: string;
}

export interface StatutoryRuleInfo {
  effective_from: string;
  wage_ceiling: string;
  // The EPS (pension) wage ceiling is a separate dated company setting now: see effective.pension_wage_ceiling.
  edli_wage_ceiling: string;
  source: string;
}

export interface CompanyCodePfConfig {
  branch: { id: string; name: string; state: string };
  config_id: string | null;
  salary_structure: string | null;
  as_of: string;
  override: PfOverride;
  override_effective_from: string | null;
  override_reason: string;
  effective: {
    applicable: SourcedValue<boolean>;
    employee_rate: SourcedValue<string>;
    employer_rate: SourcedValue<string>;
    contribution_basis: SourcedValue<string>;
    higher_wage_ceiling: SourcedValue<string | null>;
    wage_ceiling: SourcedValue<string>;
    pension_wage_ceiling: SourcedValue<string>;
    eps_rate: SourcedValue<string>;
    edli_rate: SourcedValue<string>;
    admin_rate: SourcedValue<string>;
  };
  statutory_rule: StatutoryRuleInfo | null;
  scheduled: PfRevision[];
  history: PfRevision[];
  last_released_payroll_end: string | null;
}

/** Field-level errors: the backend sends a message, or (serializer errors) a list of messages, per field. */
export type FieldErrors = Record<string, string | string[]>;

export interface CalculationIssue {
  code: string;
  severity: "error" | "warning" | "info";
  message: string;
  employees?: string[];
}

export interface CtcPreviewRow {
  key: string;
  label: string;
  monthly: string;
  annual: string;
  taxable?: boolean;
  calculation_type?: string;
  /** Earnings: the component's code, the key an employee's override is stored under. */
  code?: string;
  included_in_ctc?: boolean;
  estimated?: boolean;
}

export interface CtcPreviewSummary {
  annual_ctc: string;
  annual_variable_pay: string;
  monthly_ctc: string;
  monthly_fixed_ctc: string;
  annual_fixed_ctc: string;
  gross_monthly: string;
  gross_annual: string;
  employee_deductions_monthly: string;
  employee_deductions_annual: string;
  employer_contributions_monthly: string;
  employer_contributions_annual: string;
  included_employer_contributions_monthly: string;
  net_monthly: string;
  net_annual: string;
  net_is_estimated: boolean;
}

export interface CtcPreview {
  calculation_version: string;
  period: { start: string; end: string };
  structure: { id: string; name: string; source: "selected" | "company_code" | "default" };
  summary: CtcPreviewSummary;
  earnings: CtcPreviewRow[];
  employer_contributions: CtcPreviewRow[];
  employee_deductions: CtcPreviewRow[];
  issues: CalculationIssue[];
}

export interface CycleTotals {
  payslip_count: number;
  outdated_count: number;
  monthly_ctc: string;
  basic: string;
  hra: string;
  gross_earnings: string;
  employee_deductions: string;
  employer_contributions: string;
  net_pay: string;
}

export interface CycleCalculationIssues {
  payslip_count: number;
  blocking_count: number;
  outdated_count: number;
  issues: CalculationIssue[];
}

/** The engine's record kept with each payslip (EmployeePayslip.calculation_details). Only what the UI reads. */
export interface PayslipCalculationDetails {
  version: string;
  period: { start: string; end: string };
  ctc: {
    monthly_ctc: string;
    monthly_fixed_ctc: string;
    included_employer_contributions: string;
    difference: string;
    reconciled: boolean;
    policy: Record<string, boolean>;
  };
  statutory_wages: {
    definition: string;
    total_remuneration: string;
    included: string;
    excluded: string;
    excluded_limit: string;
    add_back: string;
    statutory_wages: string;
  };
  pf: {
    pf_wages: string;
    contribution_base: string;
    eps_wages: string;
    edli_wages: string;
    employee_rate: string;
    employer_rate: string;
    contribution_basis: string;
    membership: string;
    eps_status: string;
    zero_reason: string;
    zero_message: string;
    notes: string[];
    sources: Record<string, string>;
    statutory_rule?: StatutoryRuleInfo;
    override_effective_from?: string | null;
  };
  esi: { note: string; state: string | null };
  pt: { state: string | null; note: string };
  tds: { regime: string; declaration_submitted: boolean; estimated: boolean; amount: string };
  issues: CalculationIssue[];
}
