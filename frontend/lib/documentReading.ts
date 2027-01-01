// Which documents can be read to fill in a record, and how the hidden form of a number is recognised. No React and no network.

import type { DocumentReadingRow, FoundField } from "@/types/documentReading";

/** The document types something is looked for in. `other` is searched for everything that has a format of its own. */
export const READABLE_DOCUMENTS = [
  { key: "pan_card", label: "PAN Card" }, { key: "aadhaar_card", label: "Aadhaar Card" }, { key: "passport_photo", label: "Passport" },
  { key: "cancelled_cheque", label: "Cancelled Cheque" }, { key: "other", label: "Another document" },
] as const;

export const FOUND_FIELD_LABELS: Record<string, string> = {
  full_name: "Full name", email: "Email", phone: "Mobile number", date_of_birth: "Date of birth", gender: "Gender", current_pin_code: "Pincode",
  pan_number: "PAN", aadhaar_number: "Aadhaar", name_as_per_aadhar: "Name as per Aadhaar", passport_number: "Passport",
  passport_issue_date: "Passport issue date", passport_expiry: "Passport expiry", passport_place_of_issue: "Place of issue",
  passport_country_of_issue: "Country of issue", account_number: "Account number", ifsc_code: "IFSC code",
};

const DATE_FIELDS = new Set(["date_of_birth", "passport_issue_date", "passport_expiry"]);
export const isDateField = (field: string): boolean => DATE_FIELDS.has(field);

export const isReadableDocument = (documentType: string): boolean =>
  documentType !== "other" && READABLE_DOCUMENTS.some(entry => entry.key === documentType);

export const documentLabel = (documentType: string): string =>
  READABLE_DOCUMENTS.find(entry => entry.key === documentType)?.label ?? documentType.replaceAll("_", " ");

/** True for a number in the hidden form the server sends ("••••234F", "XXXX XXXX 9012"). */
export const isHiddenNumber = (value: string): boolean => value.includes("•") || /^XXXX/i.test(value);

/** A number for a summary: hidden already when it came from the server, and hidden here when it was only just typed. */
export const shownHidden = (value: string, dots = "••••"): string => (value === "" || isHiddenNumber(value) ? value : `${dots}${value.slice(-4)}`);

/** Ticked at first: what is still empty. Something different on record is only replaced when HR ticks it. */
export const suggestedFields = (fields: FoundField[]): string[] => fields.filter(entry => entry.current === "" && !entry.is_same).map(entry => entry.field);

export const lockedRows = (readings: DocumentReadingRow[]): Record<string, DocumentReadingRow> =>
  Object.fromEntries(readings.filter(row => row.is_locked).map(row => [row.field, row]));

export const MIN_REASON_LENGTH = 5;
export const MAX_REASON_LENGTH = 300;
