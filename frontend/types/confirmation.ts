/** Types of the confirmation after probation (backend: views/confirmation.py). Amounts are decimal strings or numbers, as the API sends them. */
import type { CtcPreviewRow, CtcPreviewSummary } from "@/types/payrollCtc";

export type ConfirmationDocument = "letter" | "certificate";
export type ConfirmationEmailState = "waiting" | "sending" | "sent" | "failed" | "interrupted";

export interface ConfirmationRecord {
  id: string;
  status: "scheduled" | "applied";
  effective_date: string;
  applied_at: string | null;
  apply_error: string;
  designation: string;
  new_employee_id: string;
  has_internship: boolean;
  email_state: ConfirmationEmailState;
  email_error: string;
  email_attempts: number;
  emailed_at: string | null;
  created_by: string;
  created_at: string;
  /** Only for people who may see salaries. */
  annual_ctc?: string;
}

export interface ConfirmationDetails {
  can_apply: boolean;
  /** Confirmed and permanent: nothing is left for this action to do. */
  is_confirmed: boolean;
  /** An intern whose record holds no internship dates: HR can type them in, for the certificate. */
  needs_internship_dates: boolean;
  date_of_joining: string | null;
  designation: string;
  structures: { id: string; name: string }[];
  default_structure: string | null;
  confirmation: ConfirmationRecord | null;
}

export interface ConfirmationBreakup {
  summary: CtcPreviewSummary;
  earnings: CtcPreviewRow[];
  employer_contributions: CtcPreviewRow[];
  employee_deductions: CtcPreviewRow[];
}

/** What applying would do. A non-empty `problems` means it cannot go ahead, and says why. */
export interface ConfirmationPlan {
  problems: string[];
  warnings: string[];
  employee: { name: string; employee_id: string; employment_type: string; employment_status: string; designation: string; email: string };
  gets_new_id: boolean;
  documents: ConfirmationDocument[];
  structure: string;
  internship: { start: string; end: string; role: string } | null;
  breakup: ConfirmationBreakup | null;
}
