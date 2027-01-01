import { formatDate } from "@/lib/formatDate";
import { tr } from "@/lib/i18n/tr";

// ─── Leave type UI metadata ───────────────────────────────────────────────────

export type LeaveTypeKey = "casual" | "earned" | "sick" | "lwp" | "maternity" | "paternity" | "bereavement" | "comp_off";
export type DurationKey  = "full_day" | "half_morning" | "half_afternoon";
export type ReqStatus    = "pending" | "l2_pending" | "approved" | "rejected" | "cancelled";

export interface LeaveTypeConfig {
  key:         LeaveTypeKey;
  label:       string;
  shortLabel:  string;
  icon:        string;
  color:       string;
  bg:          string;
  isLwp:       boolean;
  requiresDoc: boolean;
}

export const LEAVE_TYPE_CONFIG: Record<LeaveTypeKey, LeaveTypeConfig> = {
  // color/bg reuse this app's design tokens (see globals.css) so these chips
  // stay theme-correct in dark mode instead of a fixed light-mode rgba tint.
  casual:    { key: "casual",    get label() { return tr("Casual Leave"); },      shortLabel: "CL",  icon: "ti-beach",          color: "var(--primary)",   bg: "color-mix(in srgb, var(--primary) 10%, transparent)",   isLwp: false, requiresDoc: false },
  earned:    { key: "earned",    get label() { return tr("Earned Leave"); },      shortLabel: "EL",  icon: "ti-calendar-check", color: "var(--success)",   bg: "color-mix(in srgb, var(--success) 10%, transparent)",   isLwp: false, requiresDoc: false },
  sick:      { key: "sick",      get label() { return tr("Sick Leave"); },        shortLabel: "SL",  icon: "ti-stethoscope",    color: "var(--info)",      bg: "color-mix(in srgb, var(--info) 10%, transparent)",      isLwp: false, requiresDoc: true  },
  lwp:       { key: "lwp",       get label() { return tr("Leave Without Pay"); }, shortLabel: "LWP", icon: "ti-coin-off",       color: "var(--warn)",      bg: "color-mix(in srgb, var(--warn) 10%, transparent)",      isLwp: true,  requiresDoc: false },
  maternity: { key: "maternity", get label() { return tr("Maternity Leave"); },   shortLabel: "ML",  icon: "ti-heart",          color: "var(--primary-c)", bg: "color-mix(in srgb, var(--primary-c) 12%, transparent)", isLwp: false, requiresDoc: true  },
  paternity: { key: "paternity", get label() { return tr("Paternity Leave"); },   shortLabel: "PL",  icon: "ti-baby-carriage",  color: "var(--primary-c)", bg: "color-mix(in srgb, var(--primary-c) 10%, transparent)", isLwp: false, requiresDoc: true  },
  // Added for parity with the 8 real, DB-configured LeaveType rows
  // (apps/hrms/models_leave_ledger.py) — this map previously only covered
  // the 6 legacy LEAVE_TYPE_CHOICES codes, silently missing these two.
  bereavement: { key: "bereavement", get label() { return tr("Bereavement Leave"); },  shortLabel: "BL",  icon: "ti-heart-handshake", color: "var(--on-variant)", bg: "color-mix(in srgb, var(--on-variant) 10%, transparent)", isLwp: false, requiresDoc: false },
  comp_off:    { key: "comp_off",    get label() { return tr("Compensatory Off"); },   shortLabel: "CO",  icon: "ti-clock-plus",      color: "var(--success)",    bg: "color-mix(in srgb, var(--success) 10%, transparent)",    isLwp: false, requiresDoc: false },
};

export const LEAVE_TYPES_LIST = Object.values(LEAVE_TYPE_CONFIG);

// ─── API response types ───────────────────────────────────────────────────────

export interface LeavePolicy {
  id:                    number;
  leave_type:            LeaveTypeKey;
  leave_type_display:    string;
  matches_gender_for_requester: boolean;
  /** "on_request": granted per case when the employee applies (maternity, paternity), not credited each year. */
  grant_mode?: "annual" | "on_request";
  annual_days:           number;
  can_carry_forward:     boolean;
  max_carry_forward_days: number;
  policy_note:           string;
  is_active:             boolean;
  sandwich_leave_enabled: boolean;
  convert_to_lop:        boolean;
  updated_at:            string;
}

export interface LeaveBalance {
  id:                        string;
  leave_type:                LeaveTypeKey;
  leave_type_display:        string;
  year:                      number;
  total_days:                number;
  used_days:                 number;
  carried_forward:           number;
  available_days:            number;
  /** Days asked for by requests still waiting for a decision; already subtracted from available_days. */
  pending_days?:             number;
  employee_name:             string;
  carry_forward_expiry_date: string | null; // ISO date, or null when it never expires
}

export interface LeaveRequest {
  id:                 string;
  leave_type:         LeaveTypeKey;
  leave_type_display: string;
  duration:           DurationKey;
  duration_display:   string;
  start_date:         string;
  end_date:           string;
  total_days:         number;
  lop_days:           number;
  reason:             string;
  status:             ReqStatus;
  is_lwp:             boolean;
  employee_name:      string;
  employee_code:      string;
  employee_dept:      string;
  profile_photo_url?: string | null;
  employee_branch:    string;
  l1_approver_name:   string;
  /** True when there was no manager stage for this request; l1_remarks then says why. */
  l1_skipped?:        boolean;
  /** Masked recipient for notification previews, e.g. "r***@example.com". */
  employee_email?:    string;
  l1_status:          string | null;
  l1_remarks:         string;
  l1_actioned_at:     string | null;
  l2_approver_name:   string;
  l2_status:          string | null;
  l2_remarks:         string;
  l2_actioned_at:     string | null;
  contact_during_leave: string;
  handover_to:        string;
  handover_notes:     string;
  document_url:       string | null;
  created_at:         string;
  can_approve?:       boolean;
  can_cancel?:        boolean;
  approved_by:        string | null;
  approved_at:        string | null;
}

export interface PaginatedResponse<T> {
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
  results:     T[];
}

export interface LeaveStats {
  total:        number;
  pending:      number;
  approved:     number;
  rejected:     number;
  cancelled:    number;
  lop_days:     number;
  lop_requests: number;
  year:         number;
  balances:     BalanceSummary[];
  /** Requests and approved days for each month of the year (always 12 entries). */
  monthly?:     { month: number; requests: number; approved_days: number }[];
  /** Approved days per leave type, largest first. */
  by_type?:     { leave_type: LeaveTypeKey; days: number }[];
}

export interface BalanceSummary {
  leave_type:         LeaveTypeKey;
  leave_type_display: string;
  total_days:         number;
  used_days:          number;
  available:          number;
}

export interface LeavePreviewHoliday {
  // Pre-formatted by the backend (e.g. "15 Aug") — display as-is, do not
  // pass through fmtDate (it expects an ISO date and would render "Invalid Date").
  date: string;
  name: string;
}

export interface LeavePreviewWeekOff {
  date: string;  // ISO — safe to pass through fmtDate
  day:  string;  // e.g. "Sunday" — backend-supplied, no need to recompute
}

// Confirmed shape of GET /leave/requests/?action=preview&... — see
// LeavePreview usage in ApplyLeaveForm.tsx for the full field list.
export interface LeavePreview {
  leave_type:             LeaveTypeKey;
  start_date:             string;
  end_date:               string;
  duration:               DurationKey;
  calendar_days:          number;
  company_holidays:       LeavePreviewHoliday[];
  company_holiday_count:  number;
  week_offs:              LeavePreviewWeekOff[];
  week_off_count:         number;
  sandwich_leave_enabled: boolean;
  actual_leave_days:      number;
  available_balance:      number;
  leave_days_used:        number;
  lop_days:               number;
  lop_enabled:            boolean;
  sufficient_balance:     boolean;
  warning:                string | null;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

export const STATUS_BADGE: Record<ReqStatus, string> = {
  pending:    "badge badge-warn",
  l2_pending: "badge badge-warn",
  approved:   "badge badge-success",
  rejected:   "badge badge-error",
  cancelled:  "badge badge-neutral",
};

export const STATUS_LABEL: Record<ReqStatus, string> = {
  // Who approves first and last follows the approval rule (HR, then the department head by default), so neither is named here.
  pending:    "Pending first approval",
  l2_pending: "Pending final approval",
  approved:   "Approved",
  rejected:   "Rejected",
  cancelled:  "Cancelled",
};

export function fmtDate(iso: string): string {
  if (!iso) return "—";
  return formatDate(iso);
}

export function fmtShortDate(iso: string): string {
  if (!iso) return "—";
  return formatDate(iso);
}

export function calcWorkingDays(from: string, to: string, dur: DurationKey, sandwichEnabled = false): number {
  if (!from) return 0;
  if (dur !== "full_day") return 0.5;
  const a = new Date(from + "T12:00:00");
  const b = to ? new Date(to + "T12:00:00") : a;
  if (b < a) return 0;
  let count = 0;
  const cur = new Date(a);
  while (cur <= b) {
    // Sandwich leave counts every calendar day in the range (weekends and
    // holidays included) — matches the backend's own sandwich-leave day
    // count, regardless of which days are configured as week-offs.
    if (sandwichEnabled || (cur.getDay() !== 0 && cur.getDay() !== 6)) count++;
    cur.setDate(cur.getDate() + 1);
  }
  return count;
}
