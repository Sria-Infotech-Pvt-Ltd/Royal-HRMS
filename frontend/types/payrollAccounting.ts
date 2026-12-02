// Accounting, bank file and report shapes for the new payroll engine (shadow).

export interface GlMappingRow {
  component_code: string;
  name: string;
  group: "earning" | "deduction";
  account_code: string;
  is_missing: boolean;
  account_kind: "expense" | "liability";
}

export interface JournalLine {
  account_code: string;
  cost_centre: string;
  debit: string;
  credit: string;
  narration: string;
}

export interface Journal {
  id: string;
  entry: string;
  entry_period: string;
  kind: "accrual" | "payment" | "accrual_reversal" | "payment_reversal";
  kind_display: string;
  status: "posted" | "reversed";
  reference: string;
  posting_date: string;
  total_debit: string;
  total_credit: string;
  reason: string;
  posted_by_name: string;
  lines: JournalLine[];
}

export interface ReconciliationCheck {
  name: string;
  status: "ok" | "mismatch" | "not_available";
  left_label: string;
  left: string | null;
  right_label: string;
  right: string | null;
  difference: string | null;
}

export interface Reconciliation {
  register_net: string;
  withheld: string;
  bank_total: string;
  left_out_of_bank_file: { withheld: number; no_net_pay: number; no_bank_details: number };
  checks: ReconciliationCheck[];
  all_ok: boolean;
}

export interface AccountingStatus {
  missing: string[];
  journals: Journal[];
  reconciliation: Reconciliation;
}

export interface BankColumn { header: string; source: string }

export interface BankTemplate {
  id: string;
  code: string;
  name: string;
  columns: BankColumn[];
  date_format: string;
  file_type: "csv" | "txt";
  include_header: boolean;
  file_name_pattern: string;
  is_active: boolean;
}

export interface BankPreview {
  template: string;
  count: number;
  total: string;
  excluded: { withheld: number; no_net_pay: number; no_bank_details: number };
  rows: { serial: number; employee_code: string; account: string; ifsc: string; amount: string }[];
}

export interface BankFileRecord {
  id: string;
  template_code: string;
  version: number;
  file_name: string;
  row_count: number;
  total_amount: string;
  reason: string;
  generated_by_name: string;
}

export interface ReportData {
  title: string;
  columns: { key: string; label: string }[];
  rows: Record<string, string | number>[];
  totals: Record<string, string>;
}
