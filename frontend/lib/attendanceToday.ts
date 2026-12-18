// "My Attendance Today" card — what to show for GET /attendance/today/.
// The endpoint is always the signed-in user's own day (TodayAttendanceView
// reads request.user only); this just turns its response into display state.

import type { AttendancePunch, AttendanceToday } from "@/types/dashboard";

export type TodayView =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "empty" }
  | { kind: "present"; isClockedIn: boolean; firstIn: string; lastOut: string; total: string; punches: AttendancePunch[] };

export function formatSeconds(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return `${h}h ${m}m`;
}

export function todayView(
  data: AttendanceToday | null | undefined, loading: boolean, error: string | null | undefined,
): TodayView {
  // Keep showing the last good data while a refresh is in flight.
  if (loading && !data) return { kind: "loading" };
  if (error && !data) return { kind: "error", message: "Couldn't load today's attendance." };
  if (!data || data.punches.length === 0) return { kind: "empty" };
  const firstIn = data.punches.find(p => p.type === "IN");
  const lastOut = [...data.punches].reverse().find(p => p.type === "OUT");
  return {
    kind: "present",
    isClockedIn: data.is_clocked_in ?? false,
    firstIn: firstIn?.time ?? "—",
    lastOut: lastOut?.time ?? "—",
    total: data.total_seconds > 0 ? formatSeconds(data.total_seconds) : "—",
    punches: data.punches,
  };
}

// ── Assigned shift (GET /attendance/today/ "shift", Employee Profile "shift") ──

export interface ShiftInfo {
  name: string; start_time: string; end_time: string; break_minutes?: number | null;
  effective_from: string | null; is_default: boolean;
}
export interface ShiftHistoryRow {
  shift_name: string; start_time?: string; end_time?: string;
  effective_from: string; effective_to: string | null;
}

/** "Second Half 13:30–17:30 (from 2026-12-01)" or "Company default 09:30–18:30". */
export function formatShift(shift: ShiftInfo | null | undefined): string {
  if (!shift) return "";
  const hours = `${shift.start_time}–${shift.end_time}`;
  if (shift.is_default) return `Company default ${hours}`;
  return `${shift.name} ${hours}` + (shift.effective_from ? ` (from ${shift.effective_from})` : "");
}

/** Newest first: "Second Half 13:30–17:30: 2026-12-01 onwards · UK Shift 12:00–21:00: 2026-06-01 to 2026-11-30". */
export function formatShiftHistory(rows: ShiftHistoryRow[] | null | undefined): string {
  return (rows ?? []).map(r => {
    const hours = r.start_time && r.end_time ? ` ${r.start_time}–${r.end_time}` : "";
    const span = r.effective_to ? `${r.effective_from} to ${r.effective_to}` : `${r.effective_from} onwards`;
    return `${r.shift_name}${hours}: ${span}`;
  }).join(" · ");
}
