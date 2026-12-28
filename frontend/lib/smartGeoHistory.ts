// Plain-words formatting for the Smart Geo history list: a month's name, a day's heading and lengths of time in minutes.

const MINUTES_PER_HOUR = 60;
const FIRST_MONTH = 1;
const LAST_MONTH = 12;

/** "7h 45m", "15m", "0m". */
export function formatMinutes(totalMinutes: number): string {
  const safe = Math.floor(Math.max(0, totalMinutes));
  const hours = Math.floor(safe / MINUTES_PER_HOUR);
  const minutes = safe % MINUTES_PER_HOUR;
  return hours > 0 ? `${hours}h ${String(minutes).padStart(2, "0")}m` : `${minutes}m`;
}

/** "Thu, 24 Dec" for a YYYY-MM-DD date (read at midday so no time zone can move it to another day). */
export function formatDayHeading(isoDate: string): string {
  const moment = new Date(`${isoDate}T12:00:00`);
  if (Number.isNaN(moment.getTime())) return isoDate;
  return moment.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short" });
}

/** "December 2026". */
export function formatMonthTitle(year: number, month: number): string {
  return new Date(year, month - 1, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
}

/** The month before or after (delta -1 or 1), rolling over the year. */
export function shiftMonth(year: number, month: number, delta: number): { year: number; month: number } {
  const index = year * LAST_MONTH + (month - FIRST_MONTH) + delta;
  return { year: Math.floor(index / LAST_MONTH), month: (index % LAST_MONTH) + FIRST_MONTH };
}

/** True when the month is the current month or later: the server refuses future months. */
export function isCurrentOrFutureMonth(year: number, month: number, now: Date = new Date()): boolean {
  return year * LAST_MONTH + month >= now.getFullYear() * LAST_MONTH + now.getMonth() + 1;
}

export interface DayBarSegment {
  number: number;
  leftPercent: number;
  widthPercent: number;
  startAt: string;
  endAt: string | null;
}

export interface DayBar {
  startAt: string;
  endAt: string;
  segments: DayBarSegment[];
}

interface DayBarInput {
  summary: { firstCheckIn: string | null; lastCheckOut: string | null };
  breaks: { breakNumber: number; breakStart: string; breakEnd: string | null }[];
  events: { eventTimestamp: string; countsInCalculation: boolean }[];
}

const MIN_SEGMENT_PERCENT = 0.8;

function clampPercent(value: number): number {
  return Math.min(100, Math.max(0, value));
}

/** The stay from first arrival to last departure as one bar, with each break as a slice of it. Null when the day has no span to draw. */
export function buildDayBar(day: DayBarInput): DayBar | null {
  const counted = day.events.filter(event => event.countsInCalculation).map(event => event.eventTimestamp);
  const startAt = day.summary.firstCheckIn ?? counted[0] ?? null;
  const endAt = day.summary.lastCheckOut ?? counted[counted.length - 1] ?? null;
  if (startAt === null || endAt === null) return null;
  const start = new Date(startAt).getTime();
  const end = new Date(endAt).getTime();
  if (Number.isNaN(start) || Number.isNaN(end) || end <= start) return null;
  const span = end - start;
  const segments = day.breaks.flatMap(item => {
    const breakStart = new Date(item.breakStart).getTime();
    const breakEnd = new Date(item.breakEnd ?? endAt).getTime();
    if (Number.isNaN(breakStart) || Number.isNaN(breakEnd) || breakEnd <= start || breakStart >= end) return [];
    const left = clampPercent(((Math.max(breakStart, start) - start) / span) * 100);
    const right = clampPercent(((Math.min(breakEnd, end) - start) / span) * 100);
    return [{ number: item.breakNumber, leftPercent: left, widthPercent: Math.max(MIN_SEGMENT_PERCENT, right - left), startAt: item.breakStart, endAt: item.breakEnd }];
  });
  return { startAt, endAt, segments };
}
