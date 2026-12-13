import { CalculationInputError } from './types';

const formats = new Map<string, Intl.DateTimeFormat>();

function format(timezone: string): Intl.DateTimeFormat {
  let f = formats.get(timezone);
  if (!f) {
    try {
      f = new Intl.DateTimeFormat('en-US', {
        timeZone: timezone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
      });
    } catch {
      throw new CalculationInputError('INVALID_TIMEZONE', `Unknown timezone "${timezone}".`);
    }
    formats.set(timezone, f);
  }
  return f;
}

export function assertTimezone(timezone: string): void {
  if (typeof timezone !== 'string' || timezone.length === 0) throw new CalculationInputError('INVALID_TIMEZONE', 'A timezone is required.');
  format(timezone);
}

const pad = (n: number, w = 2) => String(n).padStart(w, '0');

/** The office-local calendar date (`YYYY-MM-DD`) of an instant. */
export function localDateOf(ms: number, timezone: string): string {
  const parts = format(timezone).formatToParts(new Date(ms));
  const get = (t: string) => Number(parts.find((p) => p.type === t)!.value);
  return `${pad(get('year'), 4)}-${pad(get('month'))}-${pad(get('day'))}`;
}

export function isValidDate(s: unknown): s is string {
  if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
  const [y, m, d] = s.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
}

export function nextDate(date: string): string {
  const [y, m, d] = date.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + 1));
  return `${pad(t.getUTCFullYear(), 4)}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`;
}

const starts = new Map<string, number>();

/** The first instant of a local date: the smallest instant whose local date is >= [date] (handles DST and odd offsets). */
export function dayStartMs(date: string, timezone: string): number {
  const key = `${timezone}|${date}`;
  const cached = starts.get(key);
  if (cached !== undefined) return cached;
  const [y, m, d] = date.split('-').map(Number);
  const centre = Date.UTC(y, m - 1, d);
  let lo = Math.floor((centre - 36 * 3_600_000) / 1000);
  let hi = Math.floor((centre + 36 * 3_600_000) / 1000);
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (localDateOf(mid * 1000, timezone) >= date) hi = mid;
    else lo = mid + 1;
  }
  const result = lo * 1000;
  starts.set(key, result);
  return result;
}

export function dayBounds(date: string, timezone: string): { startMs: number; endMs: number } {
  return { startMs: dayStartMs(date, timezone), endMs: dayStartMs(nextDate(date), timezone) };
}
