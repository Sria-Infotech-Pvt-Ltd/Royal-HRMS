// Shapes the HR Performance hub reads: /performance/cycles/, /performance/reviews/hr-queue/, /performance/reviews/approvals/,
// a cycle's eligibility preview, and the rating scales and review templates HR configures.

import type { PaginatedResponse } from "./attendance"
import type { AppraisalStatus, Decision, RatingPoint } from "./appraisal"

export type CycleStatus = "draft" | "active" | "closed"
export type CycleType = "annual" | "half_yearly" | "quarterly" | "probation" | "special"

export interface ApiCycle {
  id: string
  name: string
  cycle_type: CycleType
  period_start: string
  period_end: string
  self_review_due: string
  manager_review_due: string
  hr_calibration_due: string | null
  publication_date: string | null
  status: CycleStatus
  /** Eligibility: an empty list means "no restriction" on that dimension. */
  branches: number[]
  departments: string[]
  employee_types: string[]
  selected_employees: string[]
  min_service_days: number
  template: string | null
  template_name: string
  requires_final_approval: boolean
  allow_qualitative_review: boolean
  allow_disagreement: boolean
  launched_at: string | null
  review_count: number
}

/** A cycle in the queue's cycle filter (drafts are left out: they have no appraisals yet). */
export interface CycleChoice {
  id: string
  name: string
  status: CycleStatus
  cycle_type: CycleType
}

/** What an approver can still do on an appraisal in their queue. */
export type ApprovalTask = "approve" | "decide_increment" | "decide_promotion" | "apply_increment"

/** One line of the HR review queue or the approval queue; the full appraisal is fetched when a row is opened. */
export interface AppraisalRow {
  id: string
  employee: string
  employee_name: string
  profile_photo_url?: string | null
  employee_code: string
  employee_department: string
  employee_designation: string
  employee_type: string
  employee_branch: string
  cycle: string
  cycle_name: string
  manager: string | null
  manager_name: string
  status: AppraisalStatus
  status_display: string
  self_rating: string
  self_score: string | null
  manager_rating: string
  manager_score: string | null
  final_rating: string
  final_score: string | null
  increment_decision: Decision
  promotion_decision: Decision
  is_overdue: boolean
  pending_decisions: ("increment" | "promotion")[]
  has_disagreement: boolean
  self_submitted_at: string | null
  manager_submitted_at: string | null
  hr_calibrated_at: string | null
  published_at: string | null
  acknowledged_at: string | null
  updated_at: string
  /** Approval queue only. */
  waiting_for?: ApprovalTask[]
}

/** The Overview cards; each key is also a `card` filter on the queue. */
export type StatCardKey =
  | "eligible" | "self_submitted" | "manager_completed" | "manager_pending" | "hr_pending" | "approval_pending"
  | "ready_to_publish" | "published" | "acknowledged" | "disagreements" | "without_reviewer" | "overdue" | "goals_at_risk"

export type HubStats = Record<StatCardKey, number> & {
  active_cycles: number
  by_status: Partial<Record<AppraisalStatus, number>>
}

export interface HrQueueData {
  cycles: CycleChoice[]
  stats: HubStats
  filters: { departments: string[]; employee_types: string[] }
  reviews: PaginatedResponse<AppraisalRow>
}

/** The filters the Overview and Review queue share. Empty string = not filtered. */
export interface HubFilters {
  cycle: string
  branch: string
  department: string
  employee_type: string
  search: string
  card: StatCardKey | "cancelled" | ""
  status: AppraisalStatus | ""
  page: number
}

export interface CyclePreviewEmployee {
  id: string
  name: string
  employee_code: string
  department: string
  designation: string
  employee_type: string
  reviewer: string
  template: string
  already_in_cycle: boolean
}

export interface CyclePreview {
  eligible_count: number
  without_reviewer_count: number
  already_in_cycle_count: number
  employees: CyclePreviewEmployee[]
  truncated: boolean
  conflicts: { name: string; employee_code: string; cycle: string }[]
}

export interface RatingScale {
  id: string
  code: string
  name: string
  points: RatingPoint[]
  allow_not_applicable: boolean
  is_active: boolean
}

export interface TemplateSection {
  key: string
  label: string
  weight: number
}

export interface ReviewTemplate {
  id: string
  code: string
  name: string
  rating_scale: string | null
  rating_scale_name: string
  sections: TemplateSection[]
  is_active: boolean
  departments: string[]
  designations: string[]
  employee_types: string[]
  requires_goals: boolean
}

export type { PaginatedResponse }
