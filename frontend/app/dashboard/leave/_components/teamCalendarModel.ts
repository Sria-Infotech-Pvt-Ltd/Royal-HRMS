// Pure logic behind the Team calendar (no React, no fetching), so every month shape can be tested without a browser.
import type { LeaveTypeKey } from "../_data";
import { formatDate } from "@/lib/formatDate";

export interface CalEvent {
  id:                 string;
  employee_name:      string;
  employee_code:      string;
  profile_photo_url?: string | null;
  leave_type:         LeaveTypeKey;
  leave_type_display: string;
  start_date:         string;
  end_date:           string;
  total_days:         number;
}

export const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const DAY_NAMES   = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function isoDay(year: number, month: number, day: number): string {
  return `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

/** Leaves covering one calendar day. ISO dates compare correctly as plain strings. */
export function dayEvents(events: CalEvent[], iso: string): CalEvent[] {
  return events.filter(event => event.start_date <= iso && iso <= event.end_date);
}

/** The month as a grid: leading blanks up to the first weekday (Sunday first), the days, then blanks to complete the last week. */
export function buildCells(year: number, month: number): Array<number | null> {
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth  = new Date(year, month + 1, 0).getDate();
  const cells: Array<number | null> = [
    ...Array<null>(firstWeekday).fill(null),
    ...Array.from({ length: daysInMonth }, (_, index) => index + 1),
  ];
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}

/** How many people are on leave on each day of the month (index 0 is the 1st). */
export function countsByDay(events: CalEvent[], year: number, month: number): number[] {
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  return Array.from({ length: daysInMonth }, (_, index) => {
    const people = new Set(dayEvents(events, isoDay(year, month, index + 1)).map(event => event.employee_code || event.employee_name));
    return people.size;
  });
}

/** The day with the most people away (the earliest one on a tie), or null when nobody is away all month. */
export function busiestDay(counts: number[]): { day: number; count: number } | null {
  let best: { day: number; count: number } | null = null;
  counts.forEach((count, index) => {
    if (count > 0 && (best === null || count > best.count)) best = { day: index + 1, count };
  });
  return best;
}

/** How strongly to tint a day: 0 for nobody, up to 3 for the busiest days of this month. */
export function heatLevel(count: number, maxCount: number): 0 | 1 | 2 | 3 {
  if (count <= 0 || maxCount <= 0) return 0;
  const share = count / maxCount;
  if (share > 2 / 3) return 3;
  if (share > 1 / 3) return 2;
  return 1;
}

/** The day to show details for when nobody has picked one: today if it is in this month, else the first day with leave, else the 1st. */
export function defaultDay(counts: number[], year: number, month: number, todayIso: string): string {
  if (todayIso.startsWith(isoDay(year, month, 1).slice(0, 8))) return todayIso;
  const firstBusy = counts.findIndex(count => count > 0);
  return isoDay(year, month, firstBusy === -1 ? 1 : firstBusy + 1);
}

/** Leave types that are hidden by the person's filter are left out. */
export function visibleEvents(events: CalEvent[], hiddenTypes: ReadonlySet<LeaveTypeKey>): CalEvent[] {
  return hiddenTypes.size === 0 ? events : events.filter(event => !hiddenTypes.has(event.leave_type));
}

export function initialsOf(name: string): string {
  return name.split(" ").filter(Boolean).slice(0, 2).map(part => part[0]?.toUpperCase() ?? "").join("") || "?";
}

export function shortDate(iso: string): string {
  return formatDate(iso);
}

export function weekdayName(iso: string): string {
  return DAY_NAMES[new Date(iso + "T12:00:00").getDay()];
}
