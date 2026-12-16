// Nominee details (multiple per employee). Shared by the onboarding form, the
// HR Employee Details page, the onboarding review drawer and My Profile. The
// backend (apps/accounts/nominees.py) applies the same rules; this mirrors them
// so problems show before saving. Only the full name is required.

export interface NomineeRecord {
  id?:                   number;
  full_name:             string;
  relationship:          string;
  date_of_birth:         string | null;   // YYYY-MM-DD
  gender:                string;
  phone:                 string;
  address:               string;
  nomination_type:       string;
  nomination_type_other: string;
  percentage:            string | null;   // "50.00"
  guardian_name:         string;
  guardian_relationship: string;
  guardian_phone:        string;
}

export const MAX_NOMINEES = 10;
/** The Onboarding Settings row that shows / requires this section. */
export const NOMINEE_SETTING_KEY = "nominee_details";

export const NOMINEE_RELATIONSHIPS = [
  { value: "spouse", label: "Spouse" }, { value: "father", label: "Father" },
  { value: "mother", label: "Mother" }, { value: "son", label: "Son" },
  { value: "daughter", label: "Daughter" }, { value: "brother", label: "Brother" },
  { value: "sister", label: "Sister" }, { value: "other", label: "Other" },
];
export const NOMINEE_TYPES = [
  { value: "pf", label: "PF" }, { value: "gratuity", label: "Gratuity" },
  { value: "insurance", label: "Insurance" }, { value: "other", label: "Other" },
];
export const NOMINEE_GENDERS = [
  { value: "male", label: "Male" }, { value: "female", label: "Female" }, { value: "other", label: "Other" },
];

const PHONE_RE = /^\+?[\d\s\-()./]{7,20}$/;
const PERCENT_RE = /^\d{1,3}(\.\d{1,2})?$/;

export function emptyNominee(): NomineeRecord {
  return {
    full_name: "", relationship: "", date_of_birth: null, gender: "", phone: "", address: "",
    nomination_type: "", nomination_type_other: "", percentage: null,
    guardian_name: "", guardian_relationship: "", guardian_phone: "",
  };
}

export function labelOf(options: { value: string; label: string }[], value: string): string {
  return options.find(o => o.value === value)?.label ?? "";
}

/** Under 18 on `today` (local date) — guardian fields are shown, still optional. */
export function isMinor(dob: string | null, today: Date = new Date()): boolean {
  if (!dob || !/^\d{4}-\d{2}-\d{2}$/.test(dob)) return false;
  const [y, m, d] = dob.split("-").map(Number);
  const ty = today.getFullYear(), tm = today.getMonth() + 1, td = today.getDate();
  const age = ty - y - ((tm < m || (tm === m && td < d)) ? 1 : 0);
  return age < 18;
}

function isBlank(r: NomineeRecord): boolean {
  return !r.full_name.trim() && !r.relationship && !r.date_of_birth && !r.gender && !r.phone.trim()
    && !r.address.trim() && !r.nomination_type && !r.nomination_type_other.trim() && !(r.percentage ?? "").trim()
    && !r.guardian_name.trim() && !r.guardian_relationship.trim() && !r.guardian_phone.trim();
}

/** Trimmed records with completely empty rows dropped, in the API's shape. */
export function nomineePayload(records: NomineeRecord[]): Omit<NomineeRecord, "id">[] {
  return records.filter(r => !isBlank(r)).map(r => ({
    full_name:             r.full_name.trim(),
    relationship:          r.relationship,
    date_of_birth:         r.date_of_birth || null,
    gender:                r.gender,
    phone:                 r.phone.trim(),
    address:               r.address.trim(),
    nomination_type:       r.nomination_type,
    nomination_type_other: r.nomination_type === "other" ? r.nomination_type_other.trim() : "",
    percentage:            (r.percentage ?? "").trim() || null,
    guardian_name:         r.guardian_name.trim(),
    guardian_relationship: r.guardian_relationship.trim(),
    guardian_phone:        r.guardian_phone.trim(),
  }));
}

/** First problem that blocks a final save, or null. Drafts skip this. */
export function nomineeProblem(records: NomineeRecord[], required = false): string | null {
  const list = nomineePayload(records);
  if (list.length > MAX_NOMINEES) return `You can add at most ${MAX_NOMINEES} nominees.`;
  if (required && list.length === 0) return "Please add at least one nominee.";
  const now = new Date();   // local date, not UTC (IST mornings would otherwise be "yesterday")
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const seen = new Set<string>();
  for (let i = 0; i < list.length; i++) {
    const r = list[i], n = i + 1;
    if (!r.full_name) return `Nominee ${n}: Full name is required.`;
    if (r.date_of_birth && r.date_of_birth > today) return `Nominee ${n}: Date of birth cannot be in the future.`;
    if (r.phone && !PHONE_RE.test(r.phone)) return `Nominee ${n}: Enter a valid contact number.`;
    if (r.guardian_phone && !PHONE_RE.test(r.guardian_phone)) return `Nominee ${n}: Enter a valid guardian contact number.`;
    if (r.percentage !== null) {
      const v = Number(r.percentage);
      if (!PERCENT_RE.test(r.percentage) || !(v > 0) || v > 100) {
        return `Nominee ${n}: Nomination percentage must be greater than 0 and at most 100, with up to 2 decimals.`;
      }
    }
    const key = `${r.full_name.toLowerCase()}|${r.date_of_birth ?? ""}|${r.nomination_type}`;
    if (seen.has(key)) return `Nominee ${n}: this nominee is already added for this nomination type.`;
    seen.add(key);
  }
  return null;
}
