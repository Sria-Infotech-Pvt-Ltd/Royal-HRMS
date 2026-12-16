// Previous-experience records (multiple per employee). Shared by the
// onboarding form, the HR Employee Details page and My Profile. The backend
// (apps/accounts/experience.py) applies the same rules; this mirrors them so
// problems show before saving.

export interface ExperienceRecord {
  id?:            number;
  employer:       string;
  designation:    string;
  from_date:      string | null;   // YYYY-MM-DD
  to_date:        string | null;
  leaving_reason: string;
}

export const MAX_EXPERIENCE_RECORDS = 20;
const MAX_TEXT = 200;
const MAX_REASON = 2000;

/** The three onboarding field keys these records replace in the form. */
export const EXPERIENCE_FIELD_KEYS = ["previous_employer", "previous_designation", "leaving_reason"] as const;

export function emptyExperience(): ExperienceRecord {
  return { employer: "", designation: "", from_date: null, to_date: null, leaving_reason: "" };
}

function isBlank(r: ExperienceRecord): boolean {
  return !r.employer.trim() && !r.designation.trim() && !r.from_date && !r.to_date && !r.leaving_reason.trim();
}

/** Trimmed records with completely empty rows dropped, in the API's shape. */
export function experiencePayload(records: ExperienceRecord[]): Omit<ExperienceRecord, "id">[] {
  return records.filter(r => !isBlank(r)).map(r => ({
    employer:       r.employer.trim(),
    designation:    r.designation.trim(),
    from_date:      r.from_date || null,
    to_date:        r.to_date || null,
    leaving_reason: r.leaving_reason.trim(),
  }));
}

/** First problem, or null. `today` is injectable for tests. */
export function experienceProblem(records: ExperienceRecord[], today: string = new Date().toISOString().slice(0, 10)): string | null {
  const rows = experiencePayload(records);
  if (rows.length > MAX_EXPERIENCE_RECORDS) return `You can add at most ${MAX_EXPERIENCE_RECORDS} previous experience records.`;
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const n = `Experience ${i + 1}`;
    if (!r.employer) return `${n}: Employer is required.`;
    if (r.employer.length > MAX_TEXT) return `${n}: Employer must be at most ${MAX_TEXT} characters.`;
    if (r.designation.length > MAX_TEXT) return `${n}: Designation must be at most ${MAX_TEXT} characters.`;
    if (r.leaving_reason.length > MAX_REASON) return `${n}: Reason for leaving must be at most ${MAX_REASON} characters.`;
    if (r.from_date && r.from_date > today) return `${n}: From date cannot be in the future.`;
    if (r.to_date && r.to_date > today) return `${n}: To date cannot be in the future.`;
    if (r.from_date && r.to_date && r.from_date > r.to_date) return `${n}: From date must be on or before To date.`;
  }
  return null;
}

/** "Jan 2018 – Jun 2020", "Jan 2018 – Present", or "" when no dates. */
export function experiencePeriod(r: Pick<ExperienceRecord, "from_date" | "to_date">): string {
  const fmt = (d: string) => {
    const [y, m] = d.split("-").map(Number);
    if (!y || !m) return d;
    return new Date(y, m - 1, 1).toLocaleString("en-US", { month: "short", year: "numeric" });
  };
  if (!r.from_date && !r.to_date) return "";
  return `${r.from_date ? fmt(r.from_date) : "?"} – ${r.to_date ? fmt(r.to_date) : "Present"}`;
}

export function moveExperience(records: ExperienceRecord[], index: number, delta: -1 | 1): ExperienceRecord[] {
  const target = index + delta;
  if (target < 0 || target >= records.length) return records;
  const next = [...records];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}
