// Pure helpers for the Performance screens: what each appraisal status means, the shared queue filters, and how far a
// cycle has run. No component state, so everything here is unit-tested and safe to import anywhere.

import { tr } from "@/lib/i18n/tr"
import type { AppraisalStatus, GoalStatus, RatingScaleData } from "@/types/appraisal"
import type { ApiCycle, CycleType, HubFilters, StatCardKey } from "@/types/performanceHub"

export interface StageMeta { key: AppraisalStatus; label: string; short: string; tone: "neutral" | "warn" | "info" | "success" | "error"; icon: string }

/** Every status an appraisal can have, in workflow order (backend PerformanceReview.status). */
export const STAGES: StageMeta[] = [
  { key: "not_started",    label: "Self-review not started",       short: "Not started",       tone: "neutral", icon: "ti-user-edit" },
  { key: "self_draft",     label: "Self-review in draft",          short: "Self-review draft", tone: "neutral", icon: "ti-pencil" },
  { key: "returned",       label: "Returned to the employee",      short: "Returned",          tone: "warn",    icon: "ti-arrow-back-up" },
  { key: "self_review",    label: "Waiting for the manager review", short: "With manager",     tone: "warn",    icon: "ti-user-check" },
  { key: "hr_calibration", label: "Waiting for HR calibration",    short: "To calibrate",      tone: "warn",    icon: "ti-scale" },
  { key: "final_approval", label: "Waiting for final approval",    short: "Final approval",    tone: "info",    icon: "ti-gavel" },
  { key: "approved",       label: "Approved, ready to publish",    short: "To publish",        tone: "info",    icon: "ti-send" },
  { key: "published",      label: "Published to the employee",     short: "Published",         tone: "info",    icon: "ti-eye" },
  { key: "acknowledged",   label: "Acknowledged by the employee",  short: "Acknowledged",      tone: "success", icon: "ti-circle-check" },
  { key: "completed",      label: "Completed",                     short: "Completed",         tone: "success", icon: "ti-checks" },
  { key: "cancelled",      label: "Cancelled",                     short: "Cancelled",         tone: "error",   icon: "ti-ban" },
]

/** The statuses the "Where every review is" funnel shows: everything still in the workflow or done, not cancelled ones. */
export const FUNNEL_STAGES: StageMeta[] = STAGES.filter(stage => stage.key !== "cancelled")

/** What an appraisal's status means to the reviewing manager, and whether it is waiting for them. */
export const MANAGER_STAGES: Record<AppraisalStatus, { label: string; isMine: boolean }> = {
  not_started:    { label: "Waiting for self-review", isMine: false },
  self_draft:     { label: "Self-review in draft", isMine: false },
  returned:       { label: "Returned to employee", isMine: false },
  self_review:    { label: "Ready for your assessment", isMine: true },
  hr_calibration: { label: "With HR calibration", isMine: false },
  final_approval: { label: "Waiting for final approval", isMine: false },
  approved:       { label: "Approved, to be published", isMine: false },
  published:      { label: "Published · acknowledgement due", isMine: false },
  acknowledged:   { label: "Acknowledged", isMine: false },
  completed:      { label: "Completed", isMine: false },
  cancelled:      { label: "Cancelled", isMine: false },
}

export function stageMeta(status: AppraisalStatus): StageMeta {
  return STAGES.find(stage => stage.key === status) ?? STAGES[0]
}

export type StageCounts = Record<AppraisalStatus, number> & { total: number }

/** Counts per status from the dashboard's `by_status`, with every status present; the total leaves cancelled ones out. */
export function stageCounts(byStatus: Partial<Record<AppraisalStatus, number>> | null | undefined): StageCounts {
  const counts = { total: 0 } as StageCounts // every key is filled in by the loop below
  for (const stage of STAGES) {
    counts[stage.key] = byStatus?.[stage.key] ?? 0
    if (stage.key !== "cancelled") counts.total += counts[stage.key]
  }
  return counts
}

/** Appraisals waiting for HR: to calibrate, or to publish once approved. */
export const needsHr = (status: AppraisalStatus): boolean => status === "hr_calibration" || status === "approved"

/** The Overview cards: each count comes from the server, and clicking one opens the queue narrowed to it. */
export const STAT_CARDS: { key: StatCardKey; label: string; icon: string; tone: string }[] = [
  { key: "eligible", label: "Eligible employees", icon: "ti-users", tone: "si-primary" },
  { key: "self_submitted", label: "Self-reviews submitted", icon: "ti-user-edit", tone: "si-info" },
  { key: "manager_pending", label: "Manager reviews pending", icon: "ti-hourglass", tone: "si-warn" },
  { key: "manager_completed", label: "Manager reviews completed", icon: "ti-user-check", tone: "si-success" },
  { key: "hr_pending", label: "HR calibration pending", icon: "ti-scale", tone: "si-warn" },
  { key: "approval_pending", label: "Final approval pending", icon: "ti-gavel", tone: "si-warn" },
  { key: "ready_to_publish", label: "Ready to publish", icon: "ti-send", tone: "si-info" },
  { key: "published", label: "Published", icon: "ti-eye", tone: "si-info" },
  { key: "acknowledged", label: "Acknowledged", icon: "ti-circle-check", tone: "si-success" },
  { key: "disagreements", label: "Disagreements", icon: "ti-message-report", tone: "si-error" },
  { key: "without_reviewer", label: "Without a reviewer", icon: "ti-user-question", tone: "si-error" },
  { key: "overdue", label: "Overdue", icon: "ti-clock-exclamation", tone: "si-error" },
  { key: "goals_at_risk", label: "Goals at risk", icon: "ti-alert-triangle", tone: "si-error" },
]

export const statCardLabel = (key: string): string => STAT_CARDS.find(card => card.key === key)?.label ?? (key === "cancelled" ? "Cancelled" : "")

export const percentOf = (done: number, total: number): number => (total <= 0 ? 0 : Math.min(100, Math.round((done / total) * 100)))

export const CYCLE_TYPES: { value: CycleType; label: string }[] = [
  { value: "annual", label: "Annual" },
  { value: "half_yearly", label: "Half-yearly" },
  { value: "quarterly", label: "Quarterly" },
  { value: "probation", label: "Probation" },
  { value: "special", label: "Special" },
]

export const cycleTypeLabel = (value: string): string => CYCLE_TYPES.find(item => item.value === value)?.label ?? value

export const GOAL_STATUSES: { value: GoalStatus; label: string }[] = [
  { value: "not_started", label: "Not started" },
  { value: "on_track", label: "On track" },
  { value: "at_risk", label: "At risk" },
  { value: "completed", label: "Completed" },
  { value: "not_achieved", label: "Not achieved" },
]

export const goalStatusLabel = (value: string): string => GOAL_STATUSES.find(item => item.value === value)?.label ?? value

/** A score the API sends as a decimal string, to two places ("3.4" → "3.40"); blank when there is none. */
export function formatScore(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return ""
  const number = Number(value)
  return Number.isFinite(number) ? number.toFixed(2) : ""
}

/** "4 · Exceeds Expectations": a rating with its label on the scale, or just the number when the scale has no label. */
export function ratingText(rating: string, scale: RatingScaleData | null | undefined): string {
  if (!rating) return ""
  const label = scale?.points.find(point => String(point.value) === rating)?.label
  return label ? `${rating} · ${tr(label)}` : rating
}

// ── Queue filters ────────────────────────────────────────────────────────────

export const EMPTY_FILTERS: HubFilters = { cycle: "", branch: "", department: "", employee_type: "", search: "", card: "", status: "", page: 1 }

/** True when anything besides the page narrows the list. */
export function hasActiveFilters(filters: HubFilters): boolean {
  return Object.entries(filters).some(([key, value]) => key !== "page" && String(value).trim() !== "")
}

/** The query string for /performance/reviews/hr-queue/: only the filters that are set. */
export function queueQuery(filters: HubFilters, pageSize: number): string {
  const query = new URLSearchParams({ page: String(filters.page), page_size: String(pageSize) })
  for (const key of ["cycle", "branch", "department", "employee_type", "card", "status"] as const) {
    if (filters[key]) query.set(key, filters[key])
  }
  if (filters.search.trim()) query.set("search", filters.search.trim())
  return query.toString()
}

// ── Cycle dates ──────────────────────────────────────────────────────────────

const DAY_MS = 24 * 60 * 60 * 1000

/** "2026-11-30" as that day at local midnight; null for anything that is not a date. */
export function parseDay(value: string | null | undefined): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value ?? "")
  if (!match) return null
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return Number.isNaN(date.getTime()) ? null : date
}

export const startOfDay = (date: Date): Date => new Date(date.getFullYear(), date.getMonth(), date.getDate())

/** Whole days from `from` to `to` (negative when `to` is earlier). */
export function daysBetween(from: Date, to: Date): number {
  return Math.round((startOfDay(to).getTime() - startOfDay(from).getTime()) / DAY_MS)
}

export interface Milestone { key: "start" | "self" | "manager" | "end"; label: string; date: string; percent: number; state: "done" | "next" | "later" }
export interface CycleProgress {
  /** How far through the period today is, 0 to 100. */
  percent: number
  phase: "upcoming" | "running" | "ended"
  /** Days until the period ends (running or upcoming), or 0 once it has ended. */
  daysLeft: number
  milestones: Milestone[]
}

type CycleDates = Pick<ApiCycle, "period_start" | "period_end" | "self_review_due" | "manager_review_due">

/** How far a cycle has run, and where its due dates fall along the period. Null if the dates are unusable. */
export function cycleProgress(cycle: CycleDates, today: Date): CycleProgress | null {
  const start = parseDay(cycle.period_start)
  const end = parseDay(cycle.period_end)
  if (!start || !end || end <= start) return null
  const span = daysBetween(start, end)
  const place = (date: Date) => Math.min(100, Math.max(0, (daysBetween(start, date) / span) * 100))
  const now = startOfDay(today)
  const entries: { key: Milestone["key"]; label: string; value: string }[] = [
    { key: "start", label: "Period starts", value: cycle.period_start },
    { key: "self", label: "Self reviews due", value: cycle.self_review_due },
    { key: "manager", label: "Manager reviews due", value: cycle.manager_review_due },
    { key: "end", label: "Period ends", value: cycle.period_end },
  ]
  const dated = entries.map(entry => ({ ...entry, day: parseDay(entry.value) })).filter((entry): entry is typeof entry & { day: Date } => entry.day !== null)
  const nextKey = dated.find(entry => entry.day >= now)?.key
  const milestones: Milestone[] = dated.map(entry => ({
    key: entry.key, label: entry.label, date: entry.value, percent: place(entry.day),
    state: entry.day < now ? "done" : entry.key === nextKey ? "next" : "later",
  }))
  const phase = now < start ? "upcoming" : now > end ? "ended" : "running"
  return { percent: place(now), phase, daysLeft: phase === "ended" ? 0 : Math.max(0, daysBetween(now, end)), milestones }
}

/** A short phrase for how close a date is: "today", "in 3 days", "5 days ago". */
export function relativeDay(value: string, today: Date): string {
  const day = parseDay(value)
  if (!day) return ""
  const diff = daysBetween(today, day)
  if (diff === 0) return tr("today")
  if (diff === 1) return tr("tomorrow")
  if (diff === -1) return tr("yesterday")
  return diff > 0 ? tr("in {count} days", { count: diff }) : tr("{count} days ago", { count: -diff })
}

/** The API's message for a refused request, or the fallback. */
export function apiMessage(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}
