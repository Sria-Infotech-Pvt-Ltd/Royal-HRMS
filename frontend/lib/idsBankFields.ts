// What the "Government IDs & Bank" form holds, what of it changed, and what can be refused before anything is sent.

import { NUMBER_RULES, type NumberField } from "@/lib/statutoryNumbers";
import { tr } from "@/lib/i18n/tr";
import type { BankField, IdField, IdsAndBankRecord, IdsBankField } from "@/types/idsAndBank";

export const ID_FIELDS: readonly IdField[] = ["pan_number", "aadhaar_number", "name_as_per_aadhar", "passport_number", "uan_number", "esi_number"];
export const BANK_FIELDS: readonly BankField[] = ["account_number", "ifsc_code", "bank_name", "bank_branch_name", "account_holder_name", "account_type"];

/** English labels; translated where they are shown. */
export const FIELD_LABELS: Record<IdsBankField, string> = {
  pan_number: "PAN", aadhaar_number: "Aadhaar", passport_number: "Passport", name_as_per_aadhar: "Name as per Aadhaar", uan_number: "UAN",
  esi_number: "ESI number", account_number: "Bank account", ifsc_code: "IFSC", bank_name: "Bank name", bank_branch_name: "Bank branch",
  account_holder_name: "Account holder name", account_type: "Account type",
};

/** Where the hidden form of a number is on the record. Such a field starts empty: nobody can edit a number they do not see. */
const HIDDEN_ON_RECORD = {
  pan_number: "pan_masked", aadhaar_number: "aadhaar_masked", passport_number: "passport_masked", uan_number: "uan_masked",
  account_number: "account_number_masked", ifsc_code: "ifsc_code_masked",
} as const satisfies Partial<Record<IdsBankField, keyof IdsAndBankRecord>>;

type HiddenField = keyof typeof HIDDEN_ON_RECORD;
/** The account number is typed twice, because a wrong one sends the salary to somebody else. */
export type FormField = IdsBankField | "account_number_again";
export type IdsBankForm = Record<FormField, string>;

const isHiddenField = (field: IdsBankField): field is HiddenField => field in HIDDEN_ON_RECORD;

/** The hidden form of the number on record, or "" when there is none (or the field is not a hidden one). */
export const hiddenValue = (record: IdsAndBankRecord, field: IdsBankField): string => (isHiddenField(field) ? record[HIDDEN_ON_RECORD[field]] ?? "" : "");

const shownValue = (record: IdsAndBankRecord, field: IdsBankField): string => (isHiddenField(field) ? "" : record[field] ?? "");

export const isOnRecord = (record: IdsAndBankRecord, field: IdsBankField): boolean => (hiddenValue(record, field) || shownValue(record, field)) !== "";

export function startForm(record: IdsAndBankRecord): IdsBankForm {
  const shown = (field: IdsBankField) => shownValue(record, field);
  return {
    pan_number: "", aadhaar_number: "", passport_number: "", uan_number: "", account_number: "", account_number_again: "", ifsc_code: "",
    name_as_per_aadhar: shown("name_as_per_aadhar"), esi_number: shown("esi_number"), bank_name: shown("bank_name"),
    bank_branch_name: shown("bank_branch_name"), account_holder_name: shown("account_holder_name"), account_type: shown("account_type"),
  };
}

/** Only what differs from the record. An empty hidden number means "keep the one on record". */
export function changedFields(record: IdsAndBankRecord, form: IdsBankForm): Partial<Record<IdsBankField, string>> {
  const changed = [...ID_FIELDS, ...BANK_FIELDS].filter(field => form[field].trim() !== shownValue(record, field));
  return Object.fromEntries(changed.map(field => [field, form[field].trim()]));
}

const NUMBER_MESSAGES: Record<NumberField, string> = {
  pan_number: "Enter a valid PAN (format: ABCDE1234F).", aadhaar_number: "Aadhaar must be exactly 12 digits.",
  passport_number: "Enter a valid passport number (6 to 9 letters and digits).", uan_number: "UAN must be 12 digits",
  account_number: "Account number must be between 9 and 18 digits.",
};
const NUMBER_FIELDS: readonly NumberField[] = ["pan_number", "aadhaar_number", "passport_number", "uan_number", "account_number"];
const IFSC = /^[A-Z]{4}0[A-Z0-9]{6}$/;

/** One message per field that cannot be saved. The server checks all of it again. */
export function formProblems(record: IdsAndBankRecord, form: IdsBankForm): Record<string, string> {
  const problems: Record<string, string> = {};
  for (const field of NUMBER_FIELDS) {
    if (form[field] && !NUMBER_RULES[field].isComplete(form[field])) problems[field] = tr(NUMBER_MESSAGES[field]);
  }
  if (form.esi_number && form.esi_number !== record.esi_number && !/^\d{10}$/.test(form.esi_number)) problems.esi_number = tr("ESI number must be exactly 10 digits.");
  if (form.ifsc_code && !IFSC.test(form.ifsc_code)) problems.ifsc_code = tr("Enter a valid IFSC code (format: HDFC0001234).");
  if (form.account_number && form.account_number !== form.account_number_again) problems.account_number_again = tr("The two account numbers are not the same.");
  if (form.account_number && !form.ifsc_code && !record.ifsc_code_masked) problems.ifsc_code = tr("Enter the account number and the IFSC code together.");
  if (form.ifsc_code && !form.account_number && !record.account_number_masked) problems.account_number = tr("Enter the account number and the IFSC code together.");
  return problems;
}
