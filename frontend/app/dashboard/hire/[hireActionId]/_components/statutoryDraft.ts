import type { DocumentLock } from "@/components/documents/DocumentLockNote";
import type { DocumentReadingRow } from "@/types/documentReading";
import type { NumberField } from "@/lib/statutoryNumbers";

export interface StatutoryDraft {
  pan_number: string; aadhaar_number: string; name_as_per_aadhar: string; passport_number: string; passport_expiry: string;
  passport_issue_date: string; passport_place_of_issue: string; passport_country_of_issue: string;
  uan_number: string; esi_number: string; pf_covered: string; esi_covered: string;
  account_number: string; ifsc_code: string; bank_name: string; bank_branch_address: string; account_holder_name: string;
  account_type: string;
}

export const EMPTY_STATUTORY: StatutoryDraft = {
  pan_number: "", aadhaar_number: "", name_as_per_aadhar: "", passport_number: "", passport_expiry: "",
  passport_issue_date: "", passport_place_of_issue: "", passport_country_of_issue: "",
  uan_number: "", esi_number: "", pf_covered: "true", esi_covered: "false",
  account_number: "", ifsc_code: "", bank_name: "", bank_branch_address: "", account_holder_name: "",
  account_type: "savings",
};

/** What every group of statutory fields needs. */
export interface StatutoryFieldsProps {
  value: StatutoryDraft;
  onPatch: (patch: Partial<StatutoryDraft>) => void;
  errors: Record<string, string>;
  /** Edit full record only: the stored numbers in their hidden form. A box left empty keeps what is stored. */
  onFile: Partial<Record<NumberField | "ifsc_code", string>>;
  lockFor: (field: string) => DocumentLock | undefined;
  revealFor: (field: NumberField) => (() => Promise<string>) | undefined;
}

export interface FieldLocks {
  rows: Record<string, DocumentReadingRow>;
  /** Reasons given so far, by field: a field with a reason is open for its correction. */
  reasons: Record<string, string>;
  onReason: (field: string, reason: string) => void;
}

/** Marks a field's wrapper so the wizard can find it, and so it shows red while it has a message. */
export const markField = (field: string, errors: Record<string, string>) =>
  ({ className: "f hw-field", "data-hw-field": field, "data-hw-invalid": errors[field] ? ("true" as const) : undefined });
