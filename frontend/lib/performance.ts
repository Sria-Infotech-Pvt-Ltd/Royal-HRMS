// Performance Management ('performance') and Appraisal Cycles ('appraisal') — shared types,
// labels and helpers. The backend (apps/performance) validates, scopes and calculates
// everything; these only display.

export interface Person { id: string; name: string; employee_id: string; branch: string; department: string }

export type GoalStatus = "not_started" | "in_progress" | "completed" | "overdue" | "cancelled";
export type Measure = "numeric" | "percentage" | "yes_no" | "milestone";

export interface Goal {
  id: string; employee: Person; cycle: string | null; cycle_name: string; title: string; description: string;
  category: string; start_date: string; due_date: string; measurement_type: Measure; target_value: string | null;
  actual_value: string | null; weightage: string; progress: string; achievement: string; status: GoalStatus;
  evidence: string; manager_feedback: string; assigned_by: Person | null; can_manage?: boolean;
  can_update_progress?: boolean; can_verify?: boolean; locked?: boolean; frozen?: boolean;
  reported_value: string | null; reported_achievement: string; verification_status: "pending" | "verified";
  verified_value: string | null; verified_achievement: string | null; counted_achievement: string | null;
  verified_by: Person | null; verified_at: string | null; verification_note: string;
  thresholds: { review_threshold: string; upper_limit: string; scoring_cap: string };
  updates?: { progress: string; actual_value: string | null; comment: string; by: Person | null; at: string }[];
}

export interface GoalStats {
  total: number; by_status: Record<GoalStatus, number>; completion_percent: number; average_progress: string;
}

export interface Feedback {
  id: string; recipient: Person; given_by: Person | null; feedback_type: "appreciation" | "improvement" | "general";
  text: string; visible_to_employee: boolean; created_at: string;
}

export interface Page<T> { results: T[]; count: number; page: number; page_size: number }

export const GOAL_STATUS_LABEL: Record<GoalStatus, string> = {
  not_started: "Not Started", in_progress: "In Progress", completed: "Completed", overdue: "Overdue",
  cancelled: "Cancelled",
};
export const MEASURE_LABEL: Record<Measure, string> = {
  numeric: "Numeric", percentage: "Percentage", yes_no: "Yes / No", milestone: "Milestone",
};
export const FEEDBACK_LABEL = { appreciation: "Appreciation", improvement: "Improvement", general: "General" };

// ── Appraisals ──────────────────────────────────────────────────────────────

export type QuestionType = "kpi" | "competency" | "rating" | "text";
export interface Question { key: string; text: string; type: QuestionType; weightage: string; mandatory: boolean }
export interface Section { key: string; title: string; weightage: string; questions: Question[] }
export interface Band { label: string; min: string; max: string; achievement_from?: string }
export interface Scale { id: string; name: string; min_value: string; max_value: string; bands: Band[]; is_active: boolean }
export interface Template {
  id: string; name: string; description: string; rating_scale: string; rating_scale_name: string; is_active: boolean;
  section_count: number; sections?: Section[]; used_by_cycles?: number;
}

export type CycleStatus = "draft" | "active" | "completed" | "cancelled";
export type Stage = "self_review" | "manager_review" | "final_review" | "finalized" | "acknowledged" | "cancelled";
export interface Cycle {
  id: string; name: string; cycle_type: string; period_start: string; period_end: string; template: string | null;
  template_name: string; branches: string[]; departments: string[]; self_review_enabled: boolean;
  self_review_start: string | null; self_review_deadline: string | null; manager_review_deadline: string | null;
  final_review_deadline: string | null; final_reviewer: "reporting_approver" | "hr" | "none";
  requires_acknowledgement: boolean; score_weights: Record<string, string>; goal_achievement_cap: string | null;
  review_threshold: string | null; upper_limit: string | null;
  effective_thresholds?: { review_threshold: string; upper_limit: string; scoring_cap: string };
  status: CycleStatus; launched_at: string | null; closed_at: string | null; cancel_reason: string;
  counts?: Record<Stage | "total", number>;
}

export interface AppraisalRow {
  id: string; cycle: string; cycle_name: string; cycle_status: CycleStatus; employee: Person; manager: Person | null;
  final_reviewer: Person | null; stage: Stage; final_score: string | null; final_label: string; returned: boolean;
  finalized_at: string | null; acknowledged_at: string | null; reopen_count: number; period_start: string;
  period_end: string;
}

export interface Answer { question_key: string; role: "self" | "manager" | "final"; rating: string | null; comment: string }
export interface AppraisalDetail extends AppraisalRow {
  template: { name: string; sections: Section[]; scale: { min: string; max: string; bands: Band[] } };
  score_weights: Record<string, string>; answers: Answer[];
  scores: null | { evaluation_score: string | null; competency_score: string | null; goal_achievement: string | null;
                   goal_score: string | null; final_score: string | null; final_label: string };
  return_comment: string; acknowledgement_comment: string; deadlines: Record<string, string | null>;
  my_role: "self" | "manager" | "final" | null; goals_frozen?: boolean; goals_unverified?: number;
  can: { save: boolean; submit: boolean; return: boolean; acknowledge: boolean; reopen: boolean; reassign: boolean };
  events: { action: string; from_stage?: string; to_stage: string; comment: string; by?: Person | null; at: string }[];
  goals: GoalSnapshot[];
}

/** Goal values as rated in an appraisal (live before finalization, frozen after). */
export interface GoalSnapshot {
  id: string; title: string; measurement_type: Measure; target_value: string | null; reported_value: string | null;
  verified_value: string | null; weightage: string; reported_achievement: string; verified_achievement: string | null;
  counted_achievement: string | null; verified_by: string; verified_at: string; verification_note: string;
}

export interface PerfSettings { review_threshold: string; upper_limit: string; scoring_cap: string }

/** Mirrors the backend (services.achievement_of / progress_of) for an instant preview; the
 *  backend recalculates and validates everything. */
export function previewAchievement(measure: Measure, target: string | number | null, value: string | number | null):
  { achievement: number | null; progress: number | null } {
  const v = value === "" || value === null ? NaN : Number(value);
  if (Number.isNaN(v)) return { achievement: null, progress: null };
  let ach: number | null;
  if (measure === "numeric" || measure === "percentage") {
    const t = Number(target);
    ach = t > 0 ? Math.round((v / t) * 10000) / 100 : null;
  } else {
    ach = Math.round(v * 100) / 100;
  }
  return { achievement: ach, progress: ach === null ? null : Math.min(Math.max(ach, 0), 100) };
}

export const VERIFY_LABEL = { pending: "Pending verification", verified: "Verified" };

export const STAGE_LABEL: Record<Stage, string> = {
  self_review: "Self Review", manager_review: "Manager Review", final_review: "Final Review",
  finalized: "Finalized", acknowledged: "Acknowledged", cancelled: "Cancelled",
};
export const CYCLE_STATUS_LABEL: Record<CycleStatus, string> = {
  draft: "Draft", active: "Active", completed: "Completed", cancelled: "Cancelled",
};
export const CYCLE_TYPE_LABEL: Record<string, string> = {
  monthly: "Monthly", quarterly: "Quarterly", half_yearly: "Half-yearly", annual: "Annual", custom: "Custom",
};
export const QUESTION_TYPE_LABEL: Record<QuestionType, string> = {
  kpi: "KPI", competency: "Competency", rating: "Rating", text: "Text feedback",
};
export const FINAL_REVIEWER_LABEL = {
  reporting_approver: "Reporting approver (HR if none)", hr: "HR", none: "No final review",
};
export const EVENT_LABEL: Record<string, string> = {
  launched: "Appraisal started", self_submitted: "Self-review submitted", manager_submitted: "Manager review submitted",
  finalized: "Finalized", acknowledged: "Acknowledged", returned: "Returned for correction", reopened: "Reopened",
  reassigned: "Reviewers changed", cycle_cancelled: "Cycle cancelled",
};

export function stageBadge(stage: Stage): string {
  return stage === "acknowledged" || stage === "finalized" ? "badge-success"
    : stage === "cancelled" ? "badge-neutral" : "badge-warn";
}

export function goalBadge(status: GoalStatus): string {
  return status === "completed" ? "badge-success" : status === "overdue" ? "badge-error"
    : status === "cancelled" ? "badge-neutral" : "badge-info";
}

export function apiError(err: unknown, fallback: string): string {
  return (err as { response?: { data?: { message?: string } } })?.response?.data?.message || fallback;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

/** Sum of a list of numeric strings (weightage checks in forms — the backend re-validates). */
export function total(values: (string | number)[]): number {
  return Math.round(values.reduce<number>((s, v) => s + (Number(v) || 0), 0) * 100) / 100;
}

export async function downloadCsv(get: (url: string, cfg: object) => Promise<{ data: unknown }>, url: string, name: string) {
  const res = await get(url, { responseType: "blob" });
  const href = URL.createObjectURL(res.data as Blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  a.click();
  URL.revokeObjectURL(href);
}
