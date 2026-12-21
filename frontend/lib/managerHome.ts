// Pure helpers behind the Manager dashboard (/dashboard/team). Every number is derived here from what the existing
// manager and approval APIs return, so nothing on the screen is typed in. A figure with no data source is null (a dash).
import type { ApprovalItem, ApprovalKind } from "@/app/dashboard/approvals/_data";
import { PALETTE } from "@/app/dashboard/attendance/_components/attendancePalette";
import { buildApprovalsLink } from "@/lib/approvalLink";
import type { KindCount } from "@/lib/approvalOverview";
import type { ManagerTeamAttendanceEntry } from "@/types/managerDashboard";

// Statuses where the person came in (the Attendance page's own rule, services_hr.CAME_IN).
const CAME_IN = new Set(["present", "late", "half_day", "incomplete"]);
const ATTENDANCE_PAGE = "/dashboard/attendance";

export interface TeamBreakdown {
  total: number;
  /** Came in at the office: late arrivals, half days and people not yet clocked out included. */
  present: number;
  /** Came in while an approved work-from-home request covers today. A slice of its own, so the slices add up to the team. */
  workFromHome: number;
  onLeave: number;
  absent: number;
  weeklyOff: number;
  holiday: number;
}

/** Today's team split, from each direct report's attendance status. Every status the API sends falls in exactly one group. */
export function teamBreakdown(entries: ManagerTeamAttendanceEntry[]): TeamBreakdown {
  const count = (matches: (entry: ManagerTeamAttendanceEntry) => boolean) => entries.filter(matches).length;
  return {
    total: entries.length,
    present: count(entry => CAME_IN.has(entry.status) && entry.work_mode !== "wfh"),
    workFromHome: count(entry => CAME_IN.has(entry.status) && entry.work_mode === "wfh"),
    onLeave: count(entry => entry.status === "on_leave"),
    absent: count(entry => entry.status === "absent"),
    weeklyOff: count(entry => entry.status === "weekly_off"),
    holiday: count(entry => entry.status === "holiday"),
  };
}

export interface DonutArc {
  key: string;
  label: string;
  value: number;
  color: string;
  /** The Attendance page filtered to this status, or null where that page has no such filter (holidays). */
  href: string | null;
  /** stroke-dasharray / stroke-dashoffset for a circle of the radius given to donutArcs. */
  dash: string;
  offset: number;
}

/**
 * The ring around the team count: one arc per status, sized by its share of the team, in the Attendance page's colours (absent is
 * red, so a team nobody has clocked in for yet reads as absent, not as an empty chart). Present, WFH, On Leave and Absent are always
 * listed; Weekly Off and Holiday only when someone has that status today.
 */
export function donutArcs(breakdown: TeamBreakdown, radius: number): DonutArc[] {
  const circumference = 2 * Math.PI * radius;
  const link = (status: string) => `${ATTENDANCE_PAGE}?status=${status}`;
  const parts = [
    { key: "present", label: "Present", value: breakdown.present, color: PALETTE.present, href: link("present"), isAlwaysShown: true },
    { key: "wfh", label: "WFH", value: breakdown.workFromHome, color: PALETTE.wfh, href: link("wfh"), isAlwaysShown: true },
    { key: "leave", label: "On Leave", value: breakdown.onLeave, color: PALETTE.on_leave, href: link("on_leave"), isAlwaysShown: true },
    { key: "absent", label: "Absent", value: breakdown.absent, color: PALETTE.absent, href: link("absent"), isAlwaysShown: true },
    { key: "weekly_off", label: "Weekly Off", value: breakdown.weeklyOff, color: PALETTE.weekly_off, href: link("weekly_off"), isAlwaysShown: false },
    { key: "holiday", label: "Holiday", value: breakdown.holiday, color: PALETTE.holiday, href: null, isAlwaysShown: false },
  ];
  let used = 0;
  return parts.filter(part => part.isAlwaysShown || part.value > 0).map(part => {
    const share = breakdown.total > 0 ? part.value / breakdown.total : 0;
    const length = share * circumference;
    const arc: DonutArc = {
      key: part.key, label: part.label, value: part.value, color: part.color, href: part.href,
      dash: `${length} ${circumference - length}`, offset: -used,
    };
    used += length;
    return arc;
  });
}

export interface TeamApprovalRow {
  key: ApprovalKind;
  label: string;
  sub: string;
  count: number;
  /** Team Approvals on this workflow's tab, showing what is pending. */
  href: string;
}

const LABELS: Record<ApprovalKind, string> = {
  leave: "Leave Requests", wfh: "Work From Home", expense: "Expense Requests",
  attendance_correction: "Attendance Regularization", separation: "Separation Requests",
};

/** The rows of "Pending Team Approvals": only workflows this manager may approve (absent kinds are never shown as zero). */
export function teamApprovalRows(team: KindCount[]): TeamApprovalRow[] {
  return team.map(count => ({
    key: count.kind, label: LABELS[count.kind],
    sub: `${count.pending} request${count.pending === 1 ? "" : "s"} from your team`, count: count.pending,
    href: buildApprovalsLink({ type: count.kind, status: "pending" }),
  }));
}

export function totalTeamPending(rows: TeamApprovalRow[]): number {
  return rows.reduce((sum, row) => sum + row.count, 0);
}

/** A tile's number for one workflow, or null (a dash) when the manager cannot approve that workflow. */
export function pendingFor(team: KindCount[], kind: ApprovalKind): number | null {
  return team.find(count => count.kind === kind)?.pending ?? null;
}

/**
 * Requests submitted this month that are still waiting on this person, per workflow. The approval lists only hold what
 * is waiting for the viewer, so this is deliberately "waiting", not every request the team made this month.
 */
export function waitingThisMonth(items: ApprovalItem[], now: Date): Record<ApprovalKind, number> {
  const result: Record<ApprovalKind, number> = { leave: 0, wfh: 0, expense: 0, attendance_correction: 0, separation: 0 };
  for (const item of items) {
    const submitted = new Date(item.submittedAt);
    const isThisMonth = submitted.getFullYear() === now.getFullYear() && submitted.getMonth() === now.getMonth();
    if (item.displayStatus === "pending" && isThisMonth) result[item.kind] += 1;
  }
  return result;
}

/** The month a "this month" link filters on, as YYYY-MM in the viewer's own calendar; null before the clock is read. */
export function monthKey(now: Date | null): string | null {
  return now ? `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}` : null;
}
