// Projects & Timesheets ('projects' module) — shared types, labels and helpers.
// The backend (apps/hrms/views/projects.py) validates, scopes and calculates everything;
// these only display and give instant feedback while typing.

export interface Person { id: string; name: string; employee_id: string; branch: string; department: string }
/** Assignment picker row: `assignment` is the employee's current (not ended) assignment to the project, if any. */
export interface Assignable extends Person { assignment?: { start_date: string; end_date: string | null } | null }
export interface Page<T> { results: T[]; count: number; page: number; page_size: number }

export type ProjectStatus = "active" | "on_hold" | "completed" | "archived";
export interface Project {
  id: string; project_code: string; name: string; description: string; start_date: string | null;
  end_date: string | null; status: ProjectStatus; allow_entries_when_inactive: boolean; code_mode: "auto" | "manual";
  created_by: Person | null; created_at: string; active_members?: number; members?: number; approved_hours?: string;
  /** Detail only: hours exist on any timesheet, so the project can only be archived, not deleted. */
  has_recorded_hours?: boolean;
  /** Detail only: every assignment (ended ones too) — all are removed if the project is deleted. */
  assignments_total?: number;
  /** Detail only: new assignments are allowed (Active projects only). */
  can_assign?: boolean;
}
export interface Member {
  id: string; project: string; project_code: string; project_name: string; employee: Person; start_date: string;
  end_date: string | null; is_active: boolean; upcoming: boolean; assigned_by: Person | null;
}
export interface ProjectSettings {
  suffix_digits: 3 | 4 | 5; next_sequence: number; require_full_hours_to_submit: boolean;
  discrepancy_tolerance_minutes: number; backdate_limit_days: number | null;
  updated_at: string | null; updated_by: Person | null;
}

type ProjectsUser = { is_superuser?: boolean; can_manage_branch?: boolean; permissions?: string[] } | null;
// Mirrors the backend's _company_wide: projects are company-wide, so a branch-limited role
// (Branch Admin: can_manage_branch) never may, whatever it holds.
function companyWide(user: ProjectsUser, perm: string): boolean {
  if (!user) return false;
  if (user.is_superuser) return true;
  if (user.can_manage_branch) return false;
  return (user.permissions ?? []).some(p => p === perm || p === "settings.edit");
}
/** Create, edit, activate/deactivate or delete projects (backend can_manage_projects).
 *  Assigning employees and approving timesheets are separate checks. */
export function canEditProjects(user: ProjectsUser): boolean {
  return companyWide(user, "projects.manage");
}
/** The Projects Settings tab — mirrors the backend's can_manage_settings (company-wide roles only). */
export function canEditProjectSettings(user: ProjectsUser): boolean {
  return companyWide(user, "projects.manage_settings");
}

/** Page buttons to show: always the first, last and the pages around the current one, with "…" for gaps.
 *  e.g. page 6 of 12 → [1, "…", 5, 6, 7, "…", 12]. */
export function pageWindow(page: number, pages: number): (number | "…")[] {
  const keep = new Set([1, pages, page - 1, page, page + 1].filter(p => p >= 1 && p <= pages));
  const out: (number | "…")[] = [];
  let prev = 0;
  for (const p of [...keep].sort((a, b) => a - b)) {
    if (p - prev === 2) out.push(prev + 1);          // a single hidden page is shown instead of "…"
    else if (p - prev > 2) out.push("…");
    out.push(p);
    prev = p;
  }
  return out;
}

export type TimesheetStatus = "draft" | "submitted" | "approved" | "rejected" | "returned";
export type AttendanceStatus = "verified" | "missing" | "incomplete" | "pending_correction" | "invalid_punch"
  | "unverifiable" | "not_expected" | "not_tracked";
/** The backend's attendance check for one day (it decides; the page only previews the discrepancy). */
export interface AttendanceCheck {
  status: AttendanceStatus; minutes: number | null; minutes_hours: string | null; work_mode: string;
  punch_in: string | null; punch_out: string | null; corrected: boolean; discrepancy_minutes: number;
  /** What the attendance page shows (company break / HR entry); `minutes` uses the shift's own break. */
  recorded_minutes: number | null; source: "punches" | "record" | "";
  discrepancy_hours: string; tolerance_minutes: number; flagged: boolean; needs_justification: boolean;
}
export type DayType = "working" | "holiday" | "weekly_off" | "leave" | "half_day_leave";
export interface ShiftInfo {
  day_type: DayType; shift_code: string; shift_start: string | null; shift_end: string | null; break_minutes: number;
  expected_minutes: number; expected_hours: string; holiday_name: string;
}
export interface Entry {
  id: string; project: string; project_code: string; project_name: string; minutes: number; hours: string;
  description: string;
  /** Free-text task within the project; "" on rows saved before tasks existed. */
  task?: string;
}
export interface Timesheet extends ShiftInfo {
  id: string; employee: Person; work_date: string; status: TimesheetStatus; entries: Entry[]; total_minutes: number;
  total_hours: string; remaining_minutes: number; remaining_hours: string; additional_minutes: number;
  additional_hours: string; additional_reason: string; approver: Person | null; submitted_at: string | null;
  actioned_by: Person | null; actioned_at: string | null; remarks: string; can_approve?: boolean; can_edit?: boolean;
  can_reopen?: boolean; can_view_history?: boolean; attendance_status: AttendanceStatus | ""; attendance_minutes: number | null;
  discrepancy_minutes: number; discrepancy_reason: string; flagged: boolean;
  /** Approval Rules L1 / optional L2: level 2 = approved at L1, waiting for l2_approver (status stays submitted). */
  l2_approver?: Person | null; approval_level?: number; current_approver?: Person | null;
  l1_approved_by?: Person | null; l1_approved_at?: string | null;
  /** Submitted timesheets only: the attendance as it is now, and whether it changed since submission. */
  attendance_now?: AttendanceCheck; attendance_changed?: boolean;
}
export interface WeekDay { date: string; day_type: DayType | ""; expected_minutes: number; logged_minutes: number; status: TimesheetStatus | null }
export interface DayView extends ShiftInfo {
  date: string; is_future: boolean; projects: { id: string; project_code: string; name: string; status: ProjectStatus }[];
  timesheet: Timesheet | null; require_full_hours_to_submit: boolean;
  /** Live attendance for an editable day; null once submitted (the timesheet then holds what was saved). */
  attendance: AttendanceCheck | null;
  earliest_date: string | null; outside_backdate_limit: boolean;
  /** Assignments that take no hours on this date, and why. */
  other_assignments?: { project_code: string; name: string; status: ProjectStatus; start_date: string;
                        reason: "starts_later" | "project_inactive" | "outside_project_dates" }[];
  week: { days: WeekDay[]; expected_minutes: number; logged_minutes: number; expected_hours: string; logged_hours: string;
          additional_minutes: number; additional_hours: string };
}

export const PROJECT_STATUS_LABEL: Record<ProjectStatus, string> = {
  active: "Active", on_hold: "Inactive", completed: "Completed", archived: "Archived",
};
export const TIMESHEET_STATUS_LABEL: Record<TimesheetStatus, string> = {
  draft: "Draft", submitted: "Submitted", approved: "Approved", rejected: "Rejected", returned: "Returned for Correction",
};
export const DAY_TYPE_LABEL: Record<DayType, string> = {
  working: "Working day", holiday: "Holiday", weekly_off: "Weekly off", leave: "Full-day leave",
  half_day_leave: "Half-day leave",
};
export const SUFFIX_OPTIONS = [{ value: 3, label: "001" }, { value: 4, label: "0001" }, { value: 5, label: "00001" }] as const;

export function projectBadge(s: ProjectStatus): string {
  return s === "active" ? "badge-success" : s === "on_hold" ? "badge-warn" : "badge-neutral";
}
export function timesheetBadge(s: TimesheetStatus): string {
  return s === "approved" ? "badge-success" : s === "rejected" ? "badge-error" : s === "submitted" ? "badge-info"
    : s === "returned" ? "badge-warn" : "badge-neutral";
}

export interface HistoryEntry {
  action: string; label: string; at: string; by: Person | null; reason?: string; total_minutes?: number;
  additional_minutes?: number; additional_reason?: string; attendance_status?: AttendanceStatus;
  attendance_minutes?: number | null; discrepancy_minutes?: number; discrepancy_reason?: string; flagged?: boolean;
  entries?: { project: string; task?: string; minutes: number; description: string }[];
  previous_entries?: { project: string; task?: string; minutes: number; description: string }[];
  previous_approval?: { approved_by: string | null; approved_at: string | null; total_minutes: number };
}

export const ATTENDANCE_LABEL: Record<AttendanceStatus, string> = {
  verified: "Attendance recorded", missing: "No attendance recorded", incomplete: "Attendance incomplete (no clock-out)",
  pending_correction: "Attendance correction pending", invalid_punch: "Invalid punch to be resolved",
  unverifiable: "Attendance cannot be verified automatically (overlapping shifts)", not_expected: "No attendance expected (holiday / off / leave)",
  not_tracked: "Attendance not tracked",
};
const UNRELIABLE: AttendanceStatus[] = ["missing", "incomplete", "pending_correction", "invalid_punch"];

export function attendanceBadge(s: AttendanceStatus | ""): string {
  if (s === "verified") return "badge-success";
  if (s === "unverifiable" || (s && UNRELIABLE.includes(s))) return "badge-warn";
  return "badge-neutral";
}

/**
 * Mirrors the backend rule as hours are typed: discrepancy = logged − attendance (verified days),
 * justification needed on working days when attendance is unreliable or the discrepancy exceeds the
 * tolerance. On holidays / weekly offs / leave only the additional-hours reason is asked for.
 */
export function previewAttendance(att: AttendanceCheck | null, dayType: DayType, loggedMinutes: number):
  { discrepancy: number; overTolerance: boolean; needsJustification: boolean } {
  if (!att) return { discrepancy: 0, overTolerance: false, needsJustification: false };
  const discrepancy = att.status === "verified" && att.minutes !== null ? Math.max(loggedMinutes - att.minutes, 0) : 0;
  const overTolerance = discrepancy > att.tolerance_minutes;
  const working = dayType === "working" || dayType === "half_day_leave";
  const needsJustification = working && loggedMinutes > 0 && (UNRELIABLE.includes(att.status) || overTolerance);
  return { discrepancy, overTolerance, needsJustification };
}

/** Same rule as the backend: hours like 2.5 or 2:30 → whole minutes; null when not valid. */
export function parseHours(value: string): number | null {
  const text = value.trim();
  if (!text) return null;
  const hm = /^(\d{1,2}):([0-5]\d)$/.exec(text);
  let minutes: number;
  if (hm) {
    minutes = Number(hm[1]) * 60 + Number(hm[2]);
  } else {
    if (!/^\d+(\.\d{1,2})?$/.test(text)) return null;
    const exact = Number(text) * 60;
    if (Math.abs(exact - Math.round(exact)) > 1e-9) return null;
    minutes = Math.round(exact);
  }
  return minutes > 0 && minutes <= 24 * 60 ? minutes : null;
}

/** Minutes → "7h 30m". */
export function fmtMinutes(minutes: number): string {
  const m = Math.max(0, Math.round(minutes));
  const h = Math.floor(m / 60);
  const r = m % 60;
  return r ? `${h}h ${r}m` : `${h}h`;
}

/** Same rule as the backend: initials of the meaningful words; one word → its first three letters. */
export function codePrefix(name: string): string {
  const stop = new Set(["a", "an", "and", "the", "of", "for", "to", "in", "on", "at", "by", "with", "or"]);
  const words = name.match(/[A-Za-z]+/g) ?? [];
  const meaningful = words.filter(w => !stop.has(w.toLowerCase()));
  const use = meaningful.length ? meaningful : words;
  if (!use.length) return "PRJ";
  if (use.length === 1) return use[0].slice(0, 3).toUpperCase();
  return use.slice(0, 6).map(w => w[0]).join("").toUpperCase();
}

/** Manual Project ID check (the backend re-validates and checks uniqueness). */
export function manualCodeError(code: string): string | null {
  const c = code.trim().toUpperCase();
  if (!c) return "Enter a Project ID.";
  return /^[A-Z0-9][A-Z0-9-]{1,29}$/.test(c) ? null : "Use 2–30 letters, digits or hyphens.";
}

export function apiError(err: unknown, fallback: string): string {
  return (err as { response?: { data?: { message?: string } } })?.response?.data?.message || fallback;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Status text, telling "approved at L1, waiting for L2" apart from a plain submission. */
export function timesheetStageLabel(t: Pick<Timesheet, "status" | "approval_level">): string {
  if (t.status === "submitted" && (t.approval_level ?? 1) >= 2) return "Approved at L1 · L2 pending";
  return TIMESHEET_STATUS_LABEL[t.status];
}

/** Who must act now: the L1 approver, or the L2 approver once approved at L1 (none = HR). */
export function pendingApproverName(t: Pick<Timesheet, "approver" | "current_approver" | "approval_level">): string {
  const who = (t.approval_level ?? 1) >= 2 ? t.current_approver : (t.current_approver ?? t.approver);
  return who?.name ?? "HR";
}
