// Plain-words formatting for the Smart Geo day view: clock times and lengths of time.
import type { SmartGeoDay } from "@/types/smartGeo";

const SECONDS_PER_MINUTE = 60;
const MINUTES_PER_HOUR = 60;

/** "7h 45m", "15m", "0m". Seconds below one minute show as 0m because the server works in whole minutes of evidence. */
export function formatSeconds(seconds: number): string {
  const totalMinutes = Math.floor(Math.max(0, seconds) / SECONDS_PER_MINUTE);
  const hours = Math.floor(totalMinutes / MINUTES_PER_HOUR);
  const minutes = totalMinutes % MINUTES_PER_HOUR;
  return hours > 0 ? `${hours}h ${String(minutes).padStart(2, "0")}m` : `${minutes}m`;
}

/** "08:50" in the viewer's own time zone, or "—" when there is no time. */
export function formatClock(iso: string | null): string {
  if (!iso) return "—";
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return "—";
  return moment.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
}

/** The time inside shown to people: confirmed time, or what was only observed when nothing was confirmed yet. */
export function insideSeconds(day: SmartGeoDay): number {
  return day.totals.confirmedSeconds > 0 ? day.totals.confirmedSeconds : day.totals.observedSeconds + day.totals.unverifiedSeconds;
}
