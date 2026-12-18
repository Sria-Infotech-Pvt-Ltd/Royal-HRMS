// Public application forms — shared types and pure helpers used by the public
// /apply page, the HR form editor/preview and the Interview List.
// The backend (apps/recruitment/applications.py) is the authority on every
// rule here; these checks only give the candidate instant feedback.

export type FieldType =
  | "text" | "textarea" | "number" | "date" | "dropdown" | "multiselect" | "checkbox"
  | "email" | "phone" | "url" | "file";

export const CUSTOM_FIELD_TYPES: { value: FieldType; label: string }[] = [
  { value: "text",     label: "Short text" },
  { value: "textarea", label: "Long text" },
  { value: "number",   label: "Number" },
  { value: "date",     label: "Date" },
  { value: "dropdown", label: "Dropdown" },
  { value: "multiselect", label: "Multi-select" },
  { value: "checkbox", label: "Checkbox" },
];

/** A field as HR configures it (draft or published). */
export interface FormField {
  key:        string;
  label:      string;
  type:       FieldType;
  standard:   boolean;
  visible:    boolean;
  required:   boolean;
  help_text:  string;
  options:    string[];
  max_length: number | null;
  min:        number | null;
  max:        number | null;
}

/** A field as the public page receives it (visible fields only). */
export type PublicField = Pick<FormField,
  "key" | "label" | "type" | "required" | "help_text" | "options" | "max_length" | "min" | "max">;

export interface PublicFormPayload {
  company:     { name: string; logo_url: string | null };
  position:    string;
  branch_name: string;
  form:        { name: string; description: string; version: number; fields: PublicField[] };
  fill_token:  string;
  resume:      { max_bytes: number; accept: string };
}

export type FormStatus = "draft" | "published" | "inactive";

export interface ApplicationFormSummary {
  id:                      number;
  name:                    string;
  description:             string;
  is_active:               boolean;
  status:                  FormStatus;
  version:                 number | null;
  published_at:            string | null;
  has_unpublished_changes: boolean;
  link_count:              number | null;
  application_count:       number | null;
  created_by_name:         string;
  updated_at:              string;
  /** The current user may change this form (Branch Admins: only forms they created). */
  can_edit?:               boolean;
}

export interface ApplicationFormDetail extends ApplicationFormSummary {
  fields:           FormField[];
  published_fields: FormField[] | null;
}

export type LinkStatus = "active" | "inactive" | "expired" | "limit_reached" | "form_unavailable";

export interface ApplicationLink {
  id:               number;
  form:             number;
  form_name:        string;
  position:         string;
  branch:           number | null;
  branch_name:      string;
  token:            string;
  url_path:         string;
  is_active:        boolean;
  expires_at:       string | null;
  max_submissions:  number | null;
  submission_count: number;
  status:           LinkStatus;
  created_by_name:  string;
  created_at:       string;
}

export interface SubmittedApplication {
  candidate:    number;
  form_name:    string;
  form_version: number;
  position:     string;
  branch_name:  string;
  submitted_at: string;
  answers:      { key: string; label: string; type: FieldType; value: string | number | boolean }[];
  has_resume:   boolean;
  resume_name:  string;
  resume_type:  string;
}

export const LINK_STATUS_META: Record<LinkStatus, { label: string; cls: string }> = {
  active:           { label: "Active",          cls: "badge-success" },
  inactive:         { label: "Inactive",        cls: "badge-neutral" },
  expired:          { label: "Expired",         cls: "badge-warn" },
  limit_reached:    { label: "Limit reached",   cls: "badge-warn" },
  form_unavailable: { label: "Form unavailable", cls: "badge-error" },
};

export const SOURCE_LABELS: Record<string, string> = {
  "":          "Not recorded",
  manual:      "Added by HR",
  bulk_import: "Bulk import",
  referral:    "Employee referral",
  public_link: "Application link",
};

export type AnswerValue = string | boolean | string[];
export type Answers = Record<string, AnswerValue>;

/** Field types whose answer comes from the field's list of options. */
export function hasOptions(type: FieldType): boolean {
  return type === "dropdown" || type === "multiselect";
}

// ─── Editor helpers ───────────────────────────────────────────────────────────

/** A unique field key from a label: "Preferred Shift" → "preferred_shift". */
export function fieldKeyFromLabel(label: string, existing: string[]): string {
  let base = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  if (!/^[a-z]/.test(base)) base = `field_${base}`.replace(/_+$/, "");
  base = (base || "field").slice(0, 40);
  let key = base;
  for (let i = 2; existing.includes(key); i++) key = `${base}_${i}`;
  return key;
}

export function newCustomField(label: string, type: FieldType, existing: string[]): FormField {
  return {
    key: fieldKeyFromLabel(label, existing), label, type, standard: false,
    visible: true, required: false, help_text: "",
    options: hasOptions(type) ? ["Option 1"] : [],
    max_length: type === "text" ? 200 : type === "textarea" ? 2000 : null,
    min: null, max: null,
  };
}

export function moveField(fields: FormField[], index: number, delta: -1 | 1): FormField[] {
  const target = index + delta;
  if (target < 0 || target >= fields.length) return fields;
  const out = [...fields];
  [out[index], out[target]] = [out[target], out[index]];
  return out;
}

/** The fields a candidate sees, in the shape the public page renders. */
export function toPublicFields(fields: FormField[]): PublicField[] {
  return fields.filter(f => f.visible).map(f => ({
    key: f.key, label: f.label, type: f.type, required: f.required, help_text: f.help_text,
    options: f.options, max_length: f.max_length, min: f.min, max: f.max,
  }));
}

// ─── Candidate-side helpers ───────────────────────────────────────────────────

/** After the form was updated mid-fill: keep every answer whose field still exists
 *  and still accepts it (a dropdown value must still be an option; a multi-select
 *  keeps the choices that are still options). */
export function carryOverAnswers(answers: Answers, fields: PublicField[]): Answers {
  const out: Answers = {};
  for (const f of fields) {
    if (!(f.key in answers) || f.type === "file") continue;
    const v = answers[f.key];
    if (f.type === "multiselect") {
      const kept = Array.isArray(v) ? v.filter(o => f.options.includes(o)) : [];
      if (kept.length) out[f.key] = kept;
      continue;
    }
    if (Array.isArray(v)) continue;
    if (f.type === "dropdown" && !f.options.includes(String(v))) continue;
    if (f.type === "checkbox" && typeof v !== "boolean") continue;
    out[f.key] = v;
  }
  return out;
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_RE = /^\+?[0-9]{10,15}$/;
const NAME_RE  = /^[A-Za-z][A-Za-z .'-]*$/;
const RESUME_EXTENSIONS = ["pdf", "doc", "docx"];

export function resumeError(file: File | null, maxBytes: number): string {
  if (!file) return "";
  const ext = file.name.toLowerCase().split(".").pop() ?? "";
  if (!RESUME_EXTENSIONS.includes(ext)) return "Upload your resume as a PDF, DOC or DOCX file.";
  if (file.size <= 0) return "The resume file is empty.";
  if (file.size > maxBytes) return `The resume must be ${Math.round(maxBytes / (1024 * 1024))} MB or smaller.`;
  return "";
}

/** Field key → message. Empty object means the form can be sent. */
export function validateAnswers(
  fields: PublicField[], answers: Answers, resume: File | null, maxResumeBytes: number,
): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const f of fields) {
    if (f.type === "file") {
      if (!resume && f.required) errors[f.key] = `${f.label} is required.`;
      const err = resumeError(resume, maxResumeBytes);
      if (err) errors[f.key] = err;
      continue;
    }
    const raw = answers[f.key];
    if (f.type === "checkbox") {
      if (f.required && raw !== true) errors[f.key] = `Please tick "${f.label}".`;
      continue;
    }
    if (f.type === "multiselect") {
      const chosen = Array.isArray(raw) ? raw : [];
      if (!chosen.length) {
        if (f.required) errors[f.key] = `Choose at least one option for ${f.label}.`;
      } else if (chosen.some(o => !f.options.includes(o))) {
        errors[f.key] = `Choose only the listed options for ${f.label}.`;
      }
      continue;
    }
    const value = typeof raw === "string" ? raw.trim() : "";
    if (!value) {
      if (f.required) errors[f.key] = `${f.label} is required.`;
      continue;
    }
    if (f.key === "full_name" && !NAME_RE.test(value)) {
      errors[f.key] = "Enter your name using letters, spaces, apostrophes, hyphens and periods only.";
    } else if (f.type === "email" && !EMAIL_RE.test(value)) {
      errors[f.key] = "Enter a valid email address.";
    } else if (f.type === "phone" && !PHONE_RE.test(value.replace(/[\s-]/g, ""))) {
      errors[f.key] = "Enter a valid mobile number (10 to 15 digits, optionally starting with +).";
    } else if (f.type === "url" && !/^https?:\/\/\S+\.\S+/i.test(value)) {
      errors[f.key] = `Enter a valid link for ${f.label} (starting with https://).`;
    } else if (f.type === "number") {
      const n = Number(value);
      if (!Number.isFinite(n)) errors[f.key] = `${f.label} must be a number.`;
      else if (f.min !== null && n < f.min) errors[f.key] = `${f.label} must be at least ${f.min}.`;
      else if (f.max !== null && n > f.max) errors[f.key] = `${f.label} must be at most ${f.max}.`;
    } else if (f.type === "dropdown" && !f.options.includes(value)) {
      errors[f.key] = `Choose one of the listed options for ${f.label}.`;
    } else if ((f.type === "text" || f.type === "textarea") && f.max_length && value.length > f.max_length) {
      errors[f.key] = `${f.label} must be ${f.max_length} characters or fewer.`;
    }
  }
  return errors;
}

// ─── Links and QR ─────────────────────────────────────────────────────────────

export function applicationUrl(origin: string, urlPath: string): string {
  return `${origin.replace(/\/+$/, "")}${urlPath}`;
}

export function qrFileName(position: string, branchName: string): string {
  const slug = `${position} ${branchName}`.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return `apply-${slug || "link"}-qr.png`;
}

/** A PNG data URL of the link's QR code (generated in the browser; no external service). */
export async function qrDataUrl(url: string): Promise<string> {
  const QRCode = await import("qrcode");
  return QRCode.toDataURL(url, { errorCorrectionLevel: "M", margin: 2, width: 512 });
}

/** "2026-12-31T18:30:00Z" → value for <input type="datetime-local"> in local time. */
export function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** datetime-local value (local time) → ISO string with offset for the API; "" → null. */
export function fromLocalInput(value: string): string | null {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}
