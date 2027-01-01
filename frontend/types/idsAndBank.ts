// The "Government IDs & Bank" card of an employee's record (backend: services_own_ids_bank.py and the employee record itself).

export type IdField = "pan_number" | "aadhaar_number" | "passport_number" | "name_as_per_aadhar" | "uan_number" | "esi_number";
export type BankField = "account_number" | "ifsc_code" | "account_holder_name" | "account_type" | "bank_name" | "bank_branch_name";
export type IdsBankField = IdField | BankField;

/** The part of a record this card shows. Numbers arrive hidden ("••••234F"); the full ones come from the audited reveal. */
export interface IdsAndBankRecord {
  pan_masked?: string;
  aadhaar_masked?: string;
  passport_masked?: string;
  name_as_per_aadhar?: string;
  uan_masked?: string;
  esi_number?: string;
  account_number_masked?: string;
  ifsc_code_masked?: string;
  account_holder_name?: string;
  account_type?: string;
  bank_name?: string;
  bank_branch_name?: string;
  bank_change_status?: string;
  /** Bank details the employee asked for and HR has not decided yet. */
  pending_bank?: PendingBank | null;
}

export interface PendingBank {
  /** Sent back with the decision, so that it is never about a newer request than the one shown. */
  requested_at?: string;
  account_number_masked: string;
  ifsc_code_masked: string;
  bank_name: string;
  bank_branch_name: string;
  account_holder_name: string;
  account_type: string;
}

/** Full numbers after a reveal. */
export type RevealedNumbers = Partial<Record<IdsBankField | "pending_account_number" | "pending_ifsc_code", string>>;
