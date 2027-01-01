// "joined this month", "hired in March 2026", "joiners in the last 30 days": the days the joining date must fall in.

import type { Word } from "@/lib/employeeQueryWords";

export interface JoiningPeriod { from: string; to: string; rest: Word[] }

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const YEAR = /^(19|20)\d\d$/;

function iso(date: Date): string {
  const two = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

const daysBack = (today: Date, days: number) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - days);
const monthOf = (year: number, month: number): [Date, Date] => [new Date(year, month, 1), new Date(year, month + 1, 0)];
const yearOf = (year: number): [Date, Date] => [new Date(year, 0, 1), new Date(year, 11, 31)];

/** "this month", "last week" ...: `back` is 0 for this one and 1 for the one before. Weeks start on Monday. */
function namedPeriod(unit: string, back: number, today: Date): [Date, Date] | null {
  if (unit === "month") return monthOf(today.getFullYear(), today.getMonth() - back);
  if (unit === "year") return yearOf(today.getFullYear() - back);
  if (unit !== "week") return null;
  const sinceMonday = (today.getDay() + 6) % 7 + 7 * back;
  return [daysBack(today, sinceMonday), daysBack(today, sinceMonday - 6)];
}

function lastPeriods(count: number, unit: string, today: Date): [Date, Date] | null {
  if (/^days?$/.test(unit)) return [daysBack(today, count), today];
  if (/^weeks?$/.test(unit)) return [daysBack(today, count * 7), today];
  if (!/^months?$/.test(unit)) return null;
  const [first, last] = monthOf(today.getFullYear(), today.getMonth() - count);
  first.setDate(Math.min(today.getDate(), last.getDate()));   // one month before 31 March is 28 February
  return [first, today];
}

function monthNumber(key: string): number {
  return key.length < 3 ? -1 : MONTHS.findIndex(name => name === key || (key.length <= 4 && name.startsWith(key)));
}

/** The period that starts at `words[at]`, and how many words it takes. */
function periodAt(words: Word[], at: number, today: Date): [[Date, Date] | null, number] {
  const [first, second = "", third = ""] = words.slice(at, at + 3).map(word => word.key);
  if (first === "today") return [[today, today], 1];
  if (first === "yesterday") return [[daysBack(today, 1), daysBack(today, 1)], 1];
  if (first === "this") return [namedPeriod(second, 0, today), 2];
  if (first === "last" || first === "past" || first === "previous") {
    return /^\d{1,3}$/.test(second) ? [lastPeriods(Number(second), third, today), 3] : [namedPeriod(second, 1, today), 2];
  }
  const month = monthNumber(first);
  // A month without a year is the latest one that has begun: "joined in December" asked in March means last December.
  if (month >= 0) {
    const hasYear = YEAR.test(second);
    const year = hasYear ? Number(second) : today.getFullYear() - (month > today.getMonth() ? 1 : 0);
    return [monthOf(year, month), hasYear ? 2 : 1];
  }
  return YEAR.test(first) ? [yearOf(Number(first)), 1] : [null, 0];
}

export function joiningPeriod(words: Word[], today: Date): JoiningPeriod | null {
  for (let at = 0; at < words.length; at += 1) {
    const [period, length] = periodAt(words, at, today);
    if (period) return { from: iso(period[0]), to: iso(period[1]), rest: [...words.slice(0, at), ...words.slice(at + length)] };
  }
  return null;
}
