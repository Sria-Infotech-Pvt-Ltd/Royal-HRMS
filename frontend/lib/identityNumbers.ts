// My Profile → Documents: the PAN / Aadhaar number shown under the PAN Card and
// Aadhaar Card documents. Read-only display of data My Profile already returns for
// the signed-in employee (their own profile only):
//   * PAN — EmployeeProfile.pan_number.
//   * Aadhaar — no built-in field stores the Aadhaar number; a company may collect it
//     as a custom onboarding field (EmployeeProfile.custom_field_values), which is used
//     when present. Always shown masked: XXXX XXXX 1234.
// "Not provided" when there is no value.

import type { OnboardingFieldConfig } from "@/types/onboardingFieldConfig";

export const NOT_PROVIDED = "Not provided";

const AADHAAR_WORD = /aadha?a?r/i;

/** "XXXX XXXX 1234" from any Aadhaar value (spaces / hyphens allowed); "" when it has fewer than 4 digits. */
export function maskAadhaar(value: unknown): string {
  const digits = String(value ?? "").replace(/\D/g, "");
  return digits.length >= 4 ? `XXXX XXXX ${digits.slice(-4)}` : "";
}

/** The Aadhaar number from a company's custom onboarding field (key or label mentions
 *  Aadhaar, not "name as per Aadhaar"), else "". */
export function aadhaarFromCustomFields(
  values: Record<string, unknown> | null | undefined,
  fields: OnboardingFieldConfig[],
): string {
  if (!values) return "";
  for (const f of fields) {
    if (!f.is_custom || f.field_type === "file") continue;
    const text = `${f.field_key} ${f.label}`;
    if (!AADHAAR_WORD.test(text) || /name/i.test(text)) continue;
    const v = values[f.field_key];
    if (typeof v === "string" && v.replace(/\D/g, "").length >= 4) return v;
  }
  return "";
}

/** The line shown under a document, or null for documents without an identity number. */
export function identityNumberLine(
  documentType: string,
  profile: { pan_number?: string | null; custom_field_values?: Record<string, unknown> | null } | null | undefined,
  fields: OnboardingFieldConfig[],
): string | null {
  if (documentType === "pan_card") {
    const pan = (profile?.pan_number ?? "").trim();
    return `PAN: ${pan || NOT_PROVIDED}`;
  }
  if (documentType === "aadhaar_card") {
    const masked = maskAadhaar(aadhaarFromCustomFields(profile?.custom_field_values, fields));
    return `Aadhaar: ${masked || NOT_PROVIDED}`;
  }
  return null;
}
