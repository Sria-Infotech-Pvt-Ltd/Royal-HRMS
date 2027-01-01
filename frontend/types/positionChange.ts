// Position Change Request & Approval (backend apps/accounts/views_position_change*.py). A position somebody holds changes only
// through these requests: the reporting manager raises one, HR approves it, and the server then changes the position. A superuser's
// request is approved by submitting it (is_direct).

export type PositionChangeStatus = "draft" | "pending_hr" | "approved" | "rejected" | "cancelled";

export interface PositionChangePerson {
  id: string;
  employee_id: string;
  name: string;
}

/** One line of the list (GET /position-changes/). */
export interface PositionChangeRow {
  id: string;
  /** Empty until the request is submitted. */
  request_number: string | null;
  employee: PositionChangePerson & { branch: string };
  current_position: string;
  new_position: string;
  current_department: string;
  new_department: string;
  change_type: string;
  change_type_display: string;
  requested_by: PositionChangePerson | null;
  submitted_at: string | null;
  created_at: string;
  effective_date: string | null;
  status: PositionChangeStatus;
  status_display: string;
  /** Approved, but its effective date has not come yet: the employee still holds the old position. */
  is_scheduled: boolean;
}

export interface PositionChangeDocument {
  id: string;
  file_name: string;
  file_size: number;
}

/** GET /position-changes/<id>/ : the row plus everything the detail view and the draft form show. */
export interface PositionChangeDetail extends PositionChangeRow {
  current_reporting_manager: PositionChangePerson | null;
  /** Who the organisation chart puts above the new position, while the change is open. */
  new_reporting_manager: PositionChangePerson | null;
  new_position_id: string | null;
  new_org_unit_id: string | null;
  reason: string;
  comments: string;
  is_admin_override: boolean;
  override_reason: string;
  documents: PositionChangeDocument[];
  decided_by: PositionChangePerson | null;
  decided_at: string | null;
  decision_note: string;
  applied_at: string | null;
  apply_error: string;
  can_edit: boolean;
  can_decide: boolean;
  can_cancel: boolean;
}

export interface PositionChangePage {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  results: PositionChangeRow[];
  status_counts: Record<PositionChangeStatus, number>;
  departments: string[];
}

export type PositionChangeScope = "approvals" | "mine";

export interface PositionChangeFilters {
  status: PositionChangeStatus | "";
  search: string;
  department: string;
  requested_from: string;
  requested_to: string;
}

export type PositionChangeSortField = "request_number" | "employee" | "submitted_at" | "effective_date" | "status" | "change_type";

/** The request that keeps a new one from being raised for the same employee. */
export interface OpenPositionChange {
  id: string;
  request_number: string;
  status: PositionChangeStatus;
  status_display: string;
  is_scheduled: boolean;
  effective_date: string;
  new_position: string;
}

/** One line of my team (GET /position-changes/team/): somebody the signed-in person may request a change for. */
export interface PositionChangeTeamMember extends PositionChangePerson {
  current_position: string;
  department: string;
  open_request: OpenPositionChange | null;
  has_draft: boolean;
}

export interface PositionChangeTeamPage {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  results: PositionChangeTeamMember[];
}

/** GET /employees/<code>/position-change/ */
export interface PositionChangeState {
  can_raise: boolean;
  /** An HR Admin raising for somebody without a reporting manager: they have to say why. */
  is_admin_override: boolean;
  /** A superuser, or somebody an administrator allowed to: submitting changes the position without an approval. */
  is_direct: boolean;
  open_request: OpenPositionChange | null;
}

/** GET /employees/<code>/position-change/form/ : the automatically filled part of the form. */
export interface PositionChangeFormData extends PositionChangeState {
  employee: PositionChangePerson;
  department: string;
  current_position: string;
  current_position_since: string | null;
  reporting_manager: PositionChangePerson | null;
  /** The draft this person already saved for this employee, if any. */
  draft: PositionChangeDetail | null;
  max_backdate_days: number;
  max_days_ahead: number;
  change_types: { value: string; label: string }[];
}

export interface PositionChangeSeat {
  id: string;
  title: string;
  seat_name: string;
  grade: string;
  org_unit_id: string;
  org_unit_name: string;
  can_manage_team: boolean;
}

/** GET /employees/<code>/position-change/options/?effective_date= */
export interface PositionChangeOptions {
  positions: PositionChangeSeat[];
  org_units: { id: string; name: string }[];
}

/** A position or org unit already chosen on the screen that opens the form. */
export type PositionPick = Pick<PositionChangeValues, "new_position" | "new_org_unit">;

/** What the raiser types. Empty strings mean "not chosen yet". */
export interface PositionChangeValues {
  new_position: string;
  new_org_unit: string;
  change_type: string;
  effective_date: string;
  reason: string;
  comments: string;
  override_reason: string;
}

/** GET /employees/<code>/position-history/ : one closed request. Rows are never edited or removed. */
export interface PositionHistoryRow {
  id: string;
  request_number: string;
  previous_position: string;
  new_position: string;
  previous_department: string;
  new_department: string;
  change_type: string;
  change_type_display: string;
  requested_by_name: string;
  decided_by_name: string;
  requested_at: string | null;
  decided_at: string | null;
  effective_date: string;
  reason: string;
  final_status: PositionChangeStatus;
  final_status_display: string;
  is_scheduled: boolean;
}

export interface PositionHistoryPage {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  results: PositionHistoryRow[];
}

export interface PositionChangeApprover {
  id: string;
  name: string;
  employee_id: string;
  /** Null: this person approves for every branch. */
  branch_name: string | null;
}

/** GET /position-changes/settings/ (HR Admin only). */
export interface PositionChangeSettings {
  max_backdate_days: number;
  can_admin_raise: boolean;
  approvers: PositionChangeApprover[];
  eligible_approvers: PositionChangePerson[];
  branches: { id: string; name: string }[];
}

/** Somebody an administrator allowed to change positions and org units directly. */
export interface PositionEditor {
  id: string;
  name: string;
  employee_id: string;
  /** Null: every company code. */
  branch_name: string | null;
  granted_by_name: string | null;
  /** False while the person is inactive or may no longer edit employees: the right then does nothing. */
  is_effective: boolean;
  created_at: string;
}

/** GET /position-changes/settings/editors/ */
export interface PositionEditorSettings {
  /** False until the database has the table of this feature; `waiting_message` then says so. */
  is_ready: boolean;
  waiting_message: string;
  editors: PositionEditor[];
  eligible: (PositionChangePerson & { branch: string; role: string })[];
}
