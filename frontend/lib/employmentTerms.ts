// Probation and notice periods as the screens show them. Mirrors backend apps/accounts/services_employment_defaults.py: probation is
// stored in months, and one month means exactly 30 days.

import { tr } from "@/lib/i18n/tr";

export const PROBATION_MONTHS = [1, 3, 6, 12];
export const NOTICE_DAYS = [15, 30, 45, 60, 90];
const DAYS_IN_ONE_MONTH_PROBATION = 30;

type Period = string | number | null | undefined;

const isBlank = (value: Period): boolean => value === null || value === undefined || String(value).trim() === "";

/** "30 days" for one month, "6 months" otherwise, "" when none is set. */
export function probationLabel(months: Period): string {
  if (isBlank(months)) return "";
  if (Number(months) === 1) return tr("{count} days", { count: DAYS_IN_ONE_MONTH_PROBATION });
  return tr("{count} months", { count: Number(months) });
}

export function noticeLabel(days: Period): string {
  return isBlank(days) ? "" : tr("{count} days", { count: Number(days) });
}

/** The notice an employee has to give, as the server works it out (services_notice_period.py). */
export interface NoticeSummary { current_days: number; during_probation_days: number; after_confirmation_days: number; is_on_probation: boolean }

/** "60 days", or for somebody on probation "30 days during probation, 60 days after confirmation". */
export function noticeSummaryLabel(notice: NoticeSummary | null | undefined): string {
  if (!notice) return "";
  if (!notice.is_on_probation) return noticeLabel(notice.current_days);
  return tr("{during} days during probation, {after} days after confirmation", { during: notice.during_probation_days, after: notice.after_confirmation_days });
}

/** The offered choices plus the value already saved, so a period set elsewhere (45 days, 2 months) never shows as blank. */
export function periodChoices(offered: number[], saved: Period): number[] {
  const value = Number(saved);
  if (isBlank(saved) || !Number.isFinite(value) || offered.includes(value)) return offered;
  return [...offered, value].sort((first, second) => first - second);
}

/** The day probation ends (yyyy-mm-dd): 30 days after joining for one month, whole months otherwise; "" when either is missing. */
export function probationEnd(joined: string, months: Period): string {
  const count = Number(months) || 0;
  if (!joined || !count) return "";
  const [year, month, day] = joined.split("-").map(Number);
  if (count === 1) return isoDate(Date.UTC(year, month - 1, day + DAYS_IN_ONE_MONTH_PROBATION));
  // The last day of a shorter month, never a spill into the next one: 31 August + 6 months is 28 February.
  const lastDay = new Date(Date.UTC(year, month + count, 0)).getUTCDate();
  return isoDate(Date.UTC(year, month - 1 + count, Math.min(day, lastDay)));
}

function isoDate(time: number): string {
  return Number.isNaN(time) ? "" : new Date(time).toISOString().slice(0, 10);
}
