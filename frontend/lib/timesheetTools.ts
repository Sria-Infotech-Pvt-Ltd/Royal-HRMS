// Pure helpers behind the timesheet screen's one-click tools: use punch hours, fill the weekdays, copy last week, clear. They
// only ever fill EMPTY cells on days the person can type into (employed, not in the future), so a tool never overwrites what was
// typed. No React and no network.

import { cellHours, dailyTotals, formatHours, HOUR_STEP } from "@/lib/timesheet";
import type { GridLine, TimesheetDay, TimesheetLimits, TimesheetWeekView } from "@/types/timesheet";

const NON_WORKING = new Set(["weekly_off", "holiday", "on_leave"]);

/** A day the person can type into: employed and not in the future (holidays, weekly offs and leave stay open, as on the server). */
export function isOpenDay(day: TimesheetDay): boolean {
  return day.is_employed && !day.is_future;
}

/** An ordinary working day: open, and not a weekly off, holiday or leave day. */
export function isWorkingDay(day: TimesheetDay): boolean {
  return isOpenDay(day) && !NON_WORKING.has(day.status);
}

/** Punch minutes as hours rounded to the nearest quarter hour (the step the server accepts). */
export function punchedHours(day: TimesheetDay): number {
  return Math.round((day.attendance_minutes / 60) / HOUR_STEP) * HOUR_STEP;
}

function isEmpty(line: GridLine, date: string): boolean {
  return cellHours(line.cells[date]?.hours ?? "") === 0 && (line.cells[date]?.hours ?? "").trim() === "";
}

function withHours(line: GridLine, date: string, hours: number): GridLine {
  const note = line.cells[date]?.note ?? "";
  return { ...line, cells: { ...line.cells, [date]: { note, hours: formatHours(hours) } } };
}

/** Put the hours attendance recorded on each open day into this line, for the part of the day no other line already covers. */
export function fillFromPunches(lines: GridLine[], days: TimesheetDay[], lineKey: string): GridLine[] {
  const totals = dailyTotals(lines, days.map(day => day.date));
  return lines.map(line => {
    if (line.key !== lineKey) return line;
    return days.reduce((current, day) => {
      const remaining = punchedHours(day) - totals[day.date];
      return isOpenDay(day) && isEmpty(current, day.date) && remaining > 0 ? withHours(current, day.date, remaining) : current;
    }, line);
  });
}

/** Put `hours` on every working day of this line that is still empty and that no other line already fills to that amount. */
export function fillWorkingDays(lines: GridLine[], days: TimesheetDay[], lineKey: string, hours: number): GridLine[] {
  const totals = dailyTotals(lines, days.map(day => day.date));
  return lines.map(line => {
    if (line.key !== lineKey) return line;
    return days.reduce((current, day) => {
      const room = hours - totals[day.date];
      return isWorkingDay(day) && isEmpty(current, day.date) && room > 0 ? withHours(current, day.date, room) : current;
    }, line);
  });
}

function sameLine(line: GridLine, other: { assignment_id: number | null; is_internal: boolean }): boolean {
  return line.is_internal ? other.is_internal : !other.is_internal && line.assignment_id === other.assignment_id;
}

/** Copy last week's hours (by weekday, project by project) into empty open cells. Notes are not copied. Returns how many cells it filled. */
export function copyLastWeek(lines: GridLine[], days: TimesheetDay[], previous: TimesheetWeekView): { lines: GridLine[]; filled: number } {
  let filled = 0;
  const result = lines.map(line => {
    const before = previous.lines.find(candidate => sameLine(line, candidate));
    if (!before) return line;
    return days.reduce((current, day, index) => {
      const earlier = previous.days[index]?.date;
      const hours = earlier ? Number(before.entries[earlier]?.hours ?? 0) : 0;
      if (!isOpenDay(day) || hours <= 0 || !isEmpty(current, day.date)) return current;
      filled += 1;
      return withHours(current, day.date, hours);
    }, line);
  });
  return { lines: result, filled };
}

/** Empty every hours cell (notes stay). */
export function clearHours(lines: GridLine[]): GridLine[] {
  return lines.map(line => ({
    ...line,
    cells: Object.fromEntries(Object.entries(line.cells).map(([date, cell]) => [date, { ...cell, hours: "" }])),
  }));
}

export type DayState = "off" | "empty" | "under" | "ok" | "over" | "too_much";

/** How one day's total reads: against the day's hours the person is expected to work (target / 5), the warning line and the maximum. */
export function dayState(day: TimesheetDay, total: number, limits: TimesheetLimits): DayState {
  if (total > Number(limits.daily_max_hours)) return "too_much";
  if (total > Number(limits.daily_warning_hours)) return "over";
  if (!isWorkingDay(day)) return total > 0 ? "ok" : "off";
  if (total === 0) return "empty";
  return total < Number(limits.weekly_target_hours) / 5 ? "under" : "ok";
}
