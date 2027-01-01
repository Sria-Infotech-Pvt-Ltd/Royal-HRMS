// What Edit full record sends for the contact details: only what was actually changed, and never for a role that may not edit. The three
// e-mail addresses are separate: changing one never changes another.

import type { PersonalIdentityDraft } from "./editRecordForm";

export type ContactDraft = Pick<PersonalIdentityDraft, "loginEmail" | "personalEmail" | "workEmail" | "mobileNumber">;

export interface ContactChanges {
  email?: string;
  confirm_login_email_change?: boolean;
  personal_email?: string;
  work_email?: string;
  phone?: string;
}

const lastTenDigits = (value: string): string => value.replace(/\D/g, "").slice(-10);

export const isSameAddress = (first: string, second: string): boolean => first.trim().toLowerCase() === second.trim().toLowerCase();

export function buildContactChanges(draft: ContactDraft, saved: ContactDraft, canEdit: boolean, isLoginChangeConfirmed: boolean): ContactChanges {
  if (!canEdit) return {};
  const changes: ContactChanges = {};
  if (!isSameAddress(draft.loginEmail, saved.loginEmail)) {
    changes.email = draft.loginEmail.trim();
    changes.confirm_login_email_change = isLoginChangeConfirmed;
  }
  if (!isSameAddress(draft.personalEmail, saved.personalEmail)) changes.personal_email = draft.personalEmail.trim();
  if (!isSameAddress(draft.workEmail, saved.workEmail)) changes.work_email = draft.workEmail.trim();
  // A blank mobile is sent too, so the server can say it is required rather than the edit being silently dropped.
  if (lastTenDigits(draft.mobileNumber) !== lastTenDigits(saved.mobileNumber) || !draft.mobileNumber.trim()) changes.phone = draft.mobileNumber;
  return changes;
}
