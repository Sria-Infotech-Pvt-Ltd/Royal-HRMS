// Calendar dates for the "requirements before marking attendance" screens, as "YYYY-MM-DD" in the browser's own day.

/** Today plus `days`, as YYYY-MM-DD. */
export function isoDateFromToday(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

/** The server needs at least this many days between saving a Block and it starting. */
export const MIN_BLOCK_NOTICE_DAYS = 3;
export const MAX_WAIVER_DAYS = 180;
export const DEFAULT_WAIVER_DAYS = 30;
export const MIN_REASON_LENGTH = 3;
export const MAX_REASON_LENGTH = 300;
