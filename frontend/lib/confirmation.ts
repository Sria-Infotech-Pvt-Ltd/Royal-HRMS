// Small helpers of the confirmation after probation: money, and the words for its states.

import type { ConfirmationDocument, ConfirmationEmailState } from "@/types/confirmation";

/** An amount from the API as ₹1,23,456 (paise only when there are any). */
export function formatRupees(amount: string | number): string {
  const value = Number(amount);
  if (!Number.isFinite(value)) return "—";
  return `₹${value.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(value) ? 0 : 2, maximumFractionDigits: 2 })}`;
}

/** Keys of the translation files; pass them through t(). */
export const DOCUMENT_LABELS: Record<ConfirmationDocument, string> = { letter: "Offer letter", certificate: "Internship certificate" };

export const EMAIL_STATE_LABELS: Record<ConfirmationEmailState, string> = {
  waiting: "Waiting to be sent", sending: "Being sent", sent: "Sent", failed: "Not sent",
  interrupted: "Interrupted: it may or may not have been sent",
};
