// Pure helpers for the payroll committee (L1) review screens, kept here so they can be tested without a browser.

import type { CommitteeStatus } from "@/types/payrollCommittee";

export type CommitteeState = "approved" | "sent_back" | "waiting";

/** Where the committee review of a calculated payroll stands. */
export function committeeState(status: Pick<CommitteeStatus, "is_approved" | "is_sent_back">): CommitteeState {
  if (status.is_approved) return "approved";
  if (status.is_sent_back) return "sent_back";
  return "waiting";
}

/** Committee approvals still missing before the payslips may be dispatched (never below zero). */
export function approvalsStillNeeded(status: Pick<CommitteeStatus, "required_approvals" | "approved_count">): number {
  return Math.max(0, status.required_approvals - status.approved_count);
}

/** Percentage change from the previous cycle, one decimal place; null when there is nothing to compare against. */
export function percentChange(current: string | number, previous: string | number): number | null {
  const now = Number(current);
  const before = Number(previous);
  if (!Number.isFinite(now) || !Number.isFinite(before) || before === 0) return null;
  return Math.round(((now - before) / before) * 1000) / 10;
}

/** "+4.2%", "-1.5%", "0%" — the sign is always shown so a drop is never mistaken for a rise. */
export function formatChange(change: number): string {
  if (change === 0) return "0%";
  return `${change > 0 ? "+" : ""}${change}%`;
}

/** Summary amounts: rupee symbol, Indian digit grouping, no paise (the design system's rule for summaries). */
export function formatInr(value: string | number): string {
  const amount = Math.round(Number(value));
  if (!Number.isFinite(amount)) return "—";
  return `${amount < 0 ? "-" : ""}₹${Math.abs(amount).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

/** A send-back needs a reason; an approval note is optional. */
export function canSubmitDecision(isSendBack: boolean, note: string): boolean {
  return !isSendBack || note.trim().length > 0;
}
