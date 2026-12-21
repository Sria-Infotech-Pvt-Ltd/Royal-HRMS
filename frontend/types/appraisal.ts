// Shapes of one appraisal as the API returns it (backend serializers_appraisal.AppraisalReviewSerializer). What a field
// holds depends on who is asking: the employee gets blanks for confidential remarks and, until publication, for the
// manager's and HR's evaluation; the reviewer gets blanks for HR's internal remarks and salary figures.

/** Where an appraisal is in its workflow (backend PerformanceReview.status). */
export type AppraisalStatus =
  | "not_started" | "self_draft" | "returned" | "self_review" | "hr_calibration" | "final_approval"
  | "approved" | "published" | "acknowledged" | "completed" | "cancelled";

export type ViewerRole = "employee" | "reviewer" | "hr" | "approver" | "none";
export type Decision = "" | "approved" | "rejected";
export type GoalStatus = "not_started" | "on_track" | "at_risk" | "completed" | "not_achieved";

/** One rating on the cycle's scale. The suggested increment range is HR guidance and never reaches the employee. */
export interface RatingPoint {
  value: number;
  label: string;
  min_score?: string | number | null;
  max_score?: string | number | null;
  increment_min?: string | number | null;
  increment_max?: string | number | null;
}

export interface RatingScaleData {
  code: string;
  name: string;
  points: RatingPoint[];
}

/** A KRA / KPI assigned for the cycle, with the employee's progress and, once visible, the manager's rating. */
export interface AppraisalGoal {
  id: string;
  kra_name: string;
  title: string;
  description: string;
  target_metric: string;
  measurement_method: string;
  weight_percent: number | null;
  start_date: string | null;
  due_date: string | null;
  status: GoalStatus;
  actual_achievement: string;
  completion_percent: number | null;
  self_rating: string;
  outcome_measure: string;
  evidence_reference: string;
  self_comments: string;
  manager_rating: string;
  manager_comments: string;
}

export interface AppraisalAttachment {
  id: string;
  goal: string | null;
  original_name: string;
  uploaded_by_name: string;
  created_at: string;
}

export interface ActivityEntry {
  action: string;
  label: string;
  actor: string;
  at: string;
  note?: string;
}

/** Current and revised CTC for an approved increment (money as strings, the way the API sends decimals). */
export interface CompensationFigures {
  current_annual_ctc: string | null;
  current_monthly_ctc: string | null;
  approved_increment_percent: string | null;
  approved_increment_amount: string | null;
  revised_annual_ctc: string | null;
  revised_monthly_ctc: string | null;
  effective_date: string | null;
  applied: boolean;
}

export interface PreviousAppraisal {
  cycle_name: string;
  period_end: string;
  final_rating: string;
  final_score: string | null;
  approved_increment_percent: string | null;
  approved_designation: string;
}

/** The buttons that will work for the signed-in user on this appraisal right now. */
export interface AllowedActions {
  edit_self_review?: boolean;
  upload_evidence?: boolean;
  acknowledge?: boolean;
  assign_goals?: boolean;
  manager_review?: boolean;
  return_to_employee?: boolean;
  calibrate?: boolean;
  return_to_manager?: boolean;
  assign_reviewer?: boolean;
  publish?: boolean;
  cancel?: boolean;
  approve?: boolean;
  return_to_hr?: boolean;
  decide_increment?: boolean;
  decide_promotion?: boolean;
  apply_increment?: boolean;
}

export interface AppraisalReview {
  id: string;
  employee: string;
  employee_name: string;
  employee_code: string;
  employee_department: string;
  employee_designation: string;
  employee_type: string;
  employee_branch: string;
  cycle: string;
  cycle_name: string;
  cycle_type: string;
  cycle_self_review_due: string | null;
  cycle_manager_review_due: string | null;
  cycle_hr_calibration_due: string | null;
  cycle_publication_date: string | null;
  cycle_allow_disagreement: boolean;
  cycle_requires_final_approval: boolean;
  template_name: string;
  status: AppraisalStatus;
  status_display: string;
  // Self-review
  metric_reference: string;
  what_changed: string;
  key_strengths: string;
  development_areas: string;
  support_needed: string;
  next_cycle_goal: string;
  key_achievements: string;
  employee_comments: string;
  self_rating: string;
  self_score: string | null;
  self_draft_saved_at: string | null;
  self_submitted_at: string | null;
  returned_at: string | null;
  return_reason: string;
  // Manager review
  manager: string | null;
  manager_name: string;
  manager_rating: string;
  manager_score: string | null;
  manager_notes: string;
  manager_strengths: string;
  manager_improvement_areas: string;
  manager_training_recommendation: string;
  manager_remarks: string;
  manager_development_plan: string;
  manager_next_checkin: string | null;
  manager_submitted_at: string | null;
  manager_returned_at: string | null;
  manager_return_reason: string;
  recommend_increment: boolean;
  proposed_increment_percent: string | null;
  proposed_increment_amount: string | null;
  recommend_promotion: boolean;
  proposed_designation: string;
  recommend_pip: boolean;
  // HR calibration
  hr_calibrated_at: string | null;
  calibrated_by_name: string;
  final_rating: string;
  final_score: string | null;
  calibration_note: string;
  hr_increment_percent: string | null;
  hr_increment_amount: string | null;
  hr_recommend_promotion: boolean;
  hr_proposed_designation: string;
  hr_training_recommendation: string;
  hr_internal_remarks: string;
  // Approval and decisions
  approved_at: string | null;
  approved_by_name: string;
  approval_remarks: string;
  increment_decision: Decision;
  approved_increment_percent: string | null;
  approved_increment_amount: string | null;
  increment_effective_date: string | null;
  promotion_decision: Decision;
  approved_designation: string;
  pending_decisions: ("increment" | "promotion")[];
  // Publication and acknowledgement
  published_at: string | null;
  published_by_name: string;
  acknowledged_at: string | null;
  acknowledgement_comment: string;
  disagreement_raised_at: string | null;
  disagreement_remarks: string;
  cancelled_at: string | null;
  cancel_reason: string;
  // Derived
  rating_scale: RatingScaleData | null;
  section_weights: { goals: number; overall_rating: number };
  goals_required: boolean;
  /** The scale point the score falls in; the suggested increment range is left out for the employee. */
  rating_category: { value: number; label: string; increment_min?: string | number | null; increment_max?: string | number | null } | null;
  is_overdue: boolean;
  compensation: CompensationFigures | null;
  allowed_actions: AllowedActions;
  viewer_role: ViewerRole;
  goals: AppraisalGoal[];
  attachments: AppraisalAttachment[];
  previous_appraisals: PreviousAppraisal[];
  activity_history: ActivityEntry[];
}

/** The rating choices of a scale, falling back to 1-5 when the appraisal carries none. */
export function ratingOptions(scale: RatingScaleData | null | undefined): { value: string; label: string }[] {
  const points = scale?.points?.length ? scale.points : [1, 2, 3, 4, 5].map(value => ({ value, label: "" }));
  return points.map(point => ({ value: String(point.value), label: point.label }));
}
