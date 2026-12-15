// Alternative (contact) email — the same rules and messages as the backend
// (apps/accounts/models.py normalize_alternate_email / alternate_email_conflict).
// The backend also checks it isn't used by another employee; that part can
// only be answered by the server, and its message is shown as returned.

// Same pattern AddEmployeeModal uses for the primary email.
const EMAIL_RE = /^[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$/;

export const ALTERNATE_EMAIL_MAX = 254;
export const ALTERNATE_EMAIL_MESSAGES = {
  invalid:   "Please enter a valid alternative email address.",
  tooLong:   "Email address cannot exceed 254 characters.",
  samePrimary: "Alternative email must be different from your primary email.",
  taken:     "This email address is already associated with another employee.",
} as const;

/** Error message for an alternative email, or null when it's acceptable.
 *  Blank is fine (the field is optional). Compared case-insensitively and
 *  after trimming, exactly like the server. */
export function alternateEmailError(raw: string | null | undefined, primaryEmail?: string | null): string | null {
  const value = (raw ?? "").trim();
  if (!value) return null;
  if (value.length > ALTERNATE_EMAIL_MAX) return ALTERNATE_EMAIL_MESSAGES.tooLong;
  if (!EMAIL_RE.test(value)) return ALTERNATE_EMAIL_MESSAGES.invalid;
  if (primaryEmail && value.toLowerCase() === primaryEmail.trim().toLowerCase()) return ALTERNATE_EMAIL_MESSAGES.samePrimary;
  return null;
}
