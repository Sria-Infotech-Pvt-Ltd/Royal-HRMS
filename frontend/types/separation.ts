// ============================================================
//  Separation & Exit — shared types, matching the real backend
//  contract at /api/separation/requests/. Status codes and the
//  separation type/reason enums are backend-defined and fetched
//  at runtime (see /separation/types/ and /separation/reasons/)
//  rather than hardcoded — the *_display fields and the can_*
//  flags are computed server-side and must never be re-derived.
// ============================================================

import type { NoticeStatus } from "@/lib/noticePeriod";

export interface AssignedPerson {
  id:   string;
  name: string;
}

export interface SeparationLookupOption {
  value: string;
  label: string;
}

export interface ApprovalStage {
  id:             string;
  stage:          string;
  stage_display:  string;
  sequence:       number;
  status:         string;
  status_display: string;
  approver_name:  string;
  remarks:        string;
  actioned_at:    string | null;
  can_action:     boolean;
}

export interface SeparationRequest {
  id:                         string;
  request_ref:                string;
  separation_type:            string;
  separation_type_display:    string;
  reason:                     string;
  reason_display:             string;
  request_date:               string; // ISO date
  proposed_last_working_day:  string; // ISO date
  notice_period_days:         number;
  assigned_notice_period_days?: number | null;
  expected_last_working_day?: string | null;
  comments:                   string;
  status:                     string;
  status_display:             string;
  employee_name:              string;
  employee_code:              string;
  employee_department:        string;
  employee_designation:       string;
  reporting_manager:          AssignedPerson | null;
  document_url:               string | null;
  created_by_name:            string;
  approval_stages:            ApprovalStage[];
  can_approve:                boolean;
  can_cancel:                 boolean;
  can_edit:                   boolean;
  can_delete:                 boolean;
  is_own:                     boolean; // true when the viewer is the employee this request is for
  created_at:                 string; // ISO datetime
  // Notice countdown — all null until the request is fully approved
  approved_at:                string | null; // ISO datetime of the final approval
  confirmed_last_working_day: string | null; // ISO date
  notice_status:              NoticeStatus | null;
  days_remaining:             number | null;
  // Employment end (Phase 1) — set once the employee is separated or the request is withdrawn
  original_last_working_day?:  string | null; // ISO date; set only after HR changes the date
  separated_at?:               string | null; // ISO datetime
  withdrawn_at?:               string | null; // ISO datetime
  withdrawal_reason?:          string;
  date_changes?:               SeparationDateChange[];
  lifecycle_actions?:          SeparationLifecycleActions;
}

export interface SeparationDateChange {
  old_date:   string; // ISO date
  new_date:   string; // ISO date
  reason:     string;
  changed_by: string;
  changed_at: string; // ISO datetime
}

// What the viewer may do to an approved separation — computed server-side.
export interface SeparationLifecycleActions {
  withdraw:                boolean;
  change_last_working_day: boolean;
  process_separation:      boolean;
}

// Approved separations whose last working day has passed but which were not processed.
export interface SeparationBacklogRow {
  request_id:           string;
  request_number:       string;
  employee_id:          string;
  employee_name:        string;
  branch:               string;
  separation_type:      string;
  last_working_day:     string; // ISO date
  account_status:       string;
  clearance_status:     string;
  pending_approvals:    number;
  final_payroll_status: string;
}

export interface SeparationSettingsData {
  auto_separation_from: string | null; // ISO date; null = automatic separation off
  server_allowed:       boolean;       // server-level switch (AUTO_SEPARATION_ALLOWED)
  active:               boolean;
}

export interface PaginatedResponse<T> {
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
  results:     T[];
}

export type SeparationScope = "team";

export interface SeparationListParams {
  page?:            number;
  page_size?:       number;
  status?:          string;
  separation_type?: string;
  scope?:           SeparationScope | "";
  employee_id?:     string;
}

export interface KtHandoverTask {
  id:               string;
  task:             string;
  description:      string;
  assigned_to:      string | null; // User UUID
  assigned_to_name: string;
  due_date:         string | null; // ISO date
  is_completed:     boolean;
  completed_at:     string | null; // ISO datetime
  created_by_name:  string;
  created_at:       string; // ISO datetime
}

export interface ClearanceItem {
  id:                     string;
  clearance_type:         string;
  clearance_type_display: string;
  status:                 string;
  status_display:         string;
  cleared_by_name:        string;
  remarks:                string;
  actioned_at:            string | null;
  can_action:             boolean;
}

// Not fully specified by the backend team yet — kept loose with fallbacks so
// the UI degrades gracefully instead of crashing if a field name differs.
export interface SeparationDocumentItem {
  id:               string;
  name?:            string;
  file_name?:       string;
  document_url?:    string;
  url?:             string;
  uploaded_by_name?: string;
  uploaded_at?:     string;
  created_at?:      string;
}

// Matches SeparationActivitySerializer. `message` is the fully-formatted
// sentence (e.g. "Manager Approval approved by Ravi Kumar.") — the backend
// already builds it, so the frontend renders it as-is. `actor_role` is the
// actor's Role.name ("employee" / "manager" / "hr_admin" / "system_admin" /
// "branch_admin"), or "system" when no actor is attached — it drives the
// Employee / Manager / HR grouping on the profile page.
export interface SeparationActivityItem {
  id:         string;
  message:    string;
  actor_name: string;
  actor_role: string;
  created_at: string; // ISO datetime
}
