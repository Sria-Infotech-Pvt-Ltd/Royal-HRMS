// Pure logic behind the Workforce dashboard widgets (components/dashboard/workforce/). Everything is derived from what the
// dashboard endpoints return; nothing is invented. Kept free of React so each rule can be unit tested.

import { buildApprovalsLink } from "@/lib/approvalLink";
import { tr } from "@/lib/i18n/tr";
import type { DashboardOverview, HeadcountTrendPoint, HRActionQueue, RecruitmentFunnel } from "@/types/dashboard";

export type Tone = "brand" | "ok" | "warn" | "crit" | "info";

// ── Period comparison ──────────────────────────────────────────────────────────────────────────────────────────────

export interface Change { /** Percent change, rounded to 1 decimal; null when there is nothing to compare with. */ pct: number | null; isUp: boolean }

/** Change between the last two points of a series (the current month against the one before it). */
export function lastPeriodChange(series: HeadcountTrendPoint[]): Change {
  if (series.length < 2) return { pct: null, isUp: true };
  const previous = series[series.length - 2].count;
  const current = series[series.length - 1].count;
  if (previous <= 0) return { pct: null, isUp: current >= previous };
  return { pct: Math.round(((current - previous) / previous) * 1000) / 10, isUp: current >= previous };
}

/**
 * Today's attendance share against the average share of the previous six days, in percentage points. `week` is the overview's
 * weekly_attendance: the last 7 calendar days, oldest first, ending today. Days nobody attended (weekends, holidays) are skipped.
 */
export function attendanceChangePoints(todayPct: number, week: { count: number }[], total: number): number | null {
  const earlier = week.slice(0, -1).filter(day => day.count > 0);
  // No attendance at all today (a weekend, a holiday, or simply too early): a comparison would only show a meaningless drop.
  if (total <= 0 || earlier.length === 0 || todayPct <= 0) return null;
  const average = earlier.reduce((sum, day) => sum + (day.count / total) * 100, 0) / earlier.length;
  return Math.round((todayPct - average) * 10) / 10;
}

// ── Payroll steps ──────────────────────────────────────────────────────────────────────────────────────────────────

/** "attention": the cycle has moved past this step, but it still has a problem (blocked employee records). */
export type StepState = "done" | "attention" | "current" | "pending";
export interface PayrollStep { label: string; state: StepState }

// PayrollCycle.status values in the order a cycle moves through them (backend/apps/payroll/models.py).
const CYCLE_ORDER = ["draft", "attendance_pending", "attendance_approved", "processing", "payslips_generated", "query_window_open", "paid", "closed"];

/**
 * Employee data → Attendance → Processing → Final review → Paid, for the latest payroll cycle (never a cancelled one: the
 * backend leaves those out). How the system moves a cycle: attendance is approved, payslips are generated, dispatching them
 * opens the employees' query window (the final review), and the cycle is paid once the salary transfer is confirmed.
 * A step is done when the cycle is past it; the first step that is not done is the current one.
 */
export function payrollSteps(cycleStatus: string, blockedRecords: number): PayrollStep[] {
  const reached = CYCLE_ORDER.indexOf(cycleStatus);   // -1: no cycle yet
  const isPast = (status: string) => reached >= 0 && reached >= CYCLE_ORDER.indexOf(status);
  const done = [
    // Once attendance is approved this cycle's data was taken: the step is passed, shown as needing attention if records are
    // still blocked (a new hire with missing salary or bank details).
    blockedRecords === 0 || isPast("attendance_approved"),
    isPast("attendance_approved"),
    isPast("payslips_generated"),
    isPast("query_window_open"),
    isPast("paid"),
  ];
  const labels = [tr("Employee data"), tr("Attendance"), tr("Processing"), tr("Final review"), tr("Paid")];
  const firstOpen = done.indexOf(false);
  return labels.map((label, index) => {
    if (index === 0 && blockedRecords > 0 && isPast("attendance_approved")) return { label, state: "attention" };
    if (done[index]) return { label, state: "done" };
    return { label, state: index === firstOpen ? "current" : "pending" };
  });
}

// ── Priority inbox ─────────────────────────────────────────────────────────────────────────────────────────────────

export interface InboxItem { key: string; label: string; href: string; tone: Tone; count: number }

const URGENCY: Record<Tone, number> = { crit: 0, warn: 1, info: 2, brand: 3, ok: 4 };

// Blocked payroll records are urgent (critical) only this close to the pay date; otherwise they are a warning.
const PAYROLL_URGENT_DAYS = 7;

function daysUntil(isoDate: string, today: string): number {
  return Math.round((Date.parse(isoDate.slice(0, 10)) - Date.parse(today)) / 86_400_000);
}

/**
 * Work waiting on HR, most urgent first (blocking payroll near the pay date, then approvals and exits), then by size.
 * `payDate` and `today` are YYYY-MM-DD; without a pay date, blocked payroll is a warning.
 */
export function priorityItems(queue: HRActionQueue | null, overview: DashboardOverview | null, payDate = "", today = ""): InboxItem[] {
  const items: InboxItem[] = [];
  const add = (key: string, count: number | undefined, tone: Tone, href: string, label: string) => {
    if (count && count > 0) items.push({ key, count, tone, href, label });
  };
  if (overview) {
    const isPayDayNear = payDate !== "" && today !== "" && daysUntil(payDate, today) <= PAYROLL_URGENT_DAYS;
    add("payroll", overview.payroll_blocked, isPayDayNear ? "crit" : "warn", "/dashboard/payroll", tr("{count} payroll records blocked", { count: overview.payroll_blocked }));
    // Late arrivals and open punches: often normal before the shift ends, so informational, not urgent.
    add("exceptions", overview.attendance_exceptions_today, "info", "/dashboard/attendance", tr("{count} attendance exceptions today", { count: overview.attendance_exceptions_today }));
  }
  if (queue) {
    add("leave", queue.leave_approvals, "warn", buildApprovalsLink({ type: "leave", status: "pending" }), tr("{count} leave requests pending approval", { count: queue.leave_approvals }));
    add("corrections", queue.attendance_corrections, "warn", buildApprovalsLink({ type: "attendance_correction", status: "pending" }), tr("{count} attendance corrections to review", { count: queue.attendance_corrections }));
    add("expenses", queue.expense_claims, "warn", buildApprovalsLink({ type: "expense", status: "pending" }), tr("{count} expense claims to approve", { count: queue.expense_claims }));
    add("candidates", queue.candidate_reviews, "info", "/dashboard/candidate-review", tr("{count} selected candidates to review", { count: queue.candidate_reviews }));
    add("onboarding", queue.onboarding_reviews, "info", "/dashboard/onboarding-approvals", tr("{count} onboarding submissions to verify", { count: queue.onboarding_reviews }));
    // Kinds the backend sends only to people who may act on them (null otherwise, so they never show).
    // An exit ending within a week is urgent (its settlement would miss the pay run); so is a settlement still open after the
    // last working day.
    add("settlements", queue.settlement_pending ?? 0, "crit", "/dashboard/separation", tr("{count} exits past their last day without a final settlement", { count: queue.settlement_pending ?? 0 }));
    add("separations", queue.separation_pending ?? 0, (queue.separation_due_soon ?? 0) > 0 ? "crit" : "warn", "/dashboard/separation", tr("{count} exit requests to decide", { count: queue.separation_pending ?? 0 }));
    add("wfh", queue.wfh_pending ?? 0, "warn", buildApprovalsLink({ type: "wfh", status: "pending" }), tr("{count} work-from-home requests to approve", { count: queue.wfh_pending ?? 0 }));
    add("timesheets", queue.timesheet_pending ?? 0, "warn", "/dashboard/approvals?section=timesheets", tr("{count} timesheets to approve", { count: queue.timesheet_pending ?? 0 }));
    add("face-id", queue.face_id_pending ?? 0, "info", "/dashboard/face-id-registrations", tr("{count} Face ID registrations to review", { count: queue.face_id_pending ?? 0 }));
    add("probation", queue.probation_due ?? 0, "info", "/dashboard/employees", tr("{count} probations due for confirmation", { count: queue.probation_due ?? 0 }));
    add("probation-no-period", queue.probation_no_period ?? 0, "info", "/dashboard/employees", tr("{count} employees on probation with no probation period set", { count: queue.probation_no_period ?? 0 }));
  }
  const sorted = items.sort((a, b) => URGENCY[a.tone] - URGENCY[b.tone] || b.count - a.count);
  // A percentage, not a count of items, so it is not sorted with the counts: it always comes last.
  if (overview && overview.compliance_pct < 100 && overview.total_headcount > 0) {
    sorted.push({ key: "documents", count: 100 - overview.compliance_pct, tone: "info", href: "/dashboard/documents", label: tr("Document compliance at {pct}%", { pct: overview.compliance_pct }) });
  }
  return sorted;
}

// ── Recruitment pipeline ───────────────────────────────────────────────────────────────────────────────────────────

export interface PipelineStage { key: string; label: string; count: number }

export function pipelineStages(funnel: RecruitmentFunnel | null): PipelineStage[] {
  return [
    { key: "applications", label: tr("Applications"), count: funnel?.applications ?? 0 },
    { key: "screening", label: tr("Screening"), count: funnel?.screening ?? 0 },
    { key: "interview", label: tr("Interview"), count: funnel?.interview ?? 0 },
    { key: "offer", label: tr("Offer"), count: funnel?.offer ?? 0 },
    { key: "hired", label: tr("Hired"), count: funnel?.hired ?? 0 },
  ];
}

// ── Upcoming events ────────────────────────────────────────────────────────────────────────────────────────────────

/** A birthday a colleague can wish right now (it opens a week before the day). */
export interface BirthdayWishTarget { employeeId: string; name: string }
export interface DashboardEvent { key: string; date: string; title: string; detail: string; tag: string; tone: Tone; href: string /* "" = not a link */; wish?: BirthdayWishTarget }

const WISH_DAYS_AHEAD = 7;   // matches DAYS_BEFORE in backend apps/notifications/views_birthday_wish.py

interface EventSources {
  today: string;                                   // YYYY-MM-DD, the viewer's local date
  holidays: { id: string; name: string; date: string; is_optional?: boolean }[];
  anniversaries: { key: string; full_name: string; anniversary_date: string; years_completed: number }[];
  payroll: { cycle_label: string; pay_date: string; cycle_status: string } | null;
  birthdays?: { employee_id: string; full_name: string; date_of_birth: string; days_until: number }[];   // from each profile's date of birth
}

/** The next few dated events from today on: holidays, work anniversaries and the payroll pay date, soonest first. */
export function upcomingEvents({ today, holidays, anniversaries, payroll, birthdays = [] }: EventSources, limit = 4): DashboardEvent[] {
  const events: DashboardEvent[] = [];
  for (const holiday of holidays) {
    events.push({ key: `holiday-${holiday.id}`, date: holiday.date, title: holiday.name, detail: holiday.is_optional ? tr("Optional holiday") : tr("Company holiday"), tag: tr("Holiday"), tone: "ok", href: "/dashboard/leave?tab=calendar" });
  }
  // Birthdays come before work anniversaries so that, on a busy day, a birthday someone can still wish is not pushed off the list.
  for (const person of birthdays) {
    // The next occurrence of the birthday: this year's date, or next year's once it has passed.
    const [, month, day] = person.date_of_birth.slice(0, 10).split("-");
    let date = `${today.slice(0, 4)}-${month}-${day}`;
    if (date < today) date = `${Number(today.slice(0, 4)) + 1}-${month}-${day}`;
    const canWish = person.days_until >= 0 && person.days_until <= WISH_DAYS_AHEAD;
    events.push({ key: `birthday-${person.employee_id}`, date, title: tr("{name}'s birthday", { name: person.full_name }), detail: canWish ? tr("Send your wishes") : tr("Birthday"), tag: tr("Birthday"), tone: "warn", href: "", wish: canWish ? { employeeId: person.employee_id, name: person.full_name } : undefined });
  }
  for (const person of anniversaries) {
    events.push({ key: `anniversary-${person.key}`, date: person.anniversary_date, title: tr("{name}'s work anniversary", { name: person.full_name }), detail: tr("{years} years with the company", { years: person.years_completed }), tag: tr("People"), tone: "info", href: "/dashboard/employees" });
  }
  const isPaid = payroll && ["paid", "closed", "cancelled"].includes(payroll.cycle_status);
  if (payroll && !isPaid && payroll.pay_date) {
    events.push({ key: "payroll", date: payroll.pay_date, title: tr("Salary pay date"), detail: tr("Payroll for {cycle}", { cycle: payroll.cycle_label }), tag: tr("Payroll"), tone: "brand", href: "/dashboard/payroll" });
  }
  return events.filter(event => event.date.slice(0, 10) >= today).sort((a, b) => a.date.localeCompare(b.date)).slice(0, limit);
}

/** YYYY-MM-DD for the viewer's local day (toISOString would give the UTC day, which is yesterday before 5:30 in India). */
export function localIsoDate(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
