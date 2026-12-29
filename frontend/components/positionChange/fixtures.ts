// Sample data for the tests of the Position Change screens (invented people, no real records).

import type { PositionChangeDetail, PositionChangeFormData, PositionChangeOptions, PositionHistoryRow } from "@/types/positionChange";

export const MANAGER = { id: "person-manager", employee_id: "10000002", name: "Asha Manager" };
export const HR = { id: "person-hr", employee_id: "10000003", name: "Hari Approver" };
export const EMPLOYEE = { id: "person-employee", employee_id: "10000001", name: "Esha Employee" };

export function sampleRequest(over: Partial<PositionChangeDetail> = {}): PositionChangeDetail {
  return {
    id: "request-1", request_number: "PCR-2026-0001", employee: { ...EMPLOYEE, branch: "North Branch" },
    current_position: "Software Engineer", new_position: "Senior Engineer", current_department: "Delivery", new_department: "Platform",
    change_type: "promotion", change_type_display: "Promotion", requested_by: MANAGER, submitted_at: "2026-12-20T09:00:00Z", created_at: "2026-12-20T08:00:00Z",
    effective_date: "2026-12-20", status: "pending_hr", status_display: "Pending HR Approval", is_scheduled: false,
    current_reporting_manager: MANAGER, new_reporting_manager: null, new_position_id: "seat-1", new_org_unit_id: "unit-1", reason: "Ready for more responsibility",
    comments: "", is_admin_override: false, override_reason: "", documents: [], decided_by: null, decided_at: null, decision_note: "", applied_at: null,
    apply_error: "", can_edit: false, can_decide: false, can_cancel: false, ...over,
  };
}

export function sampleForm(over: Partial<PositionChangeFormData> = {}): PositionChangeFormData {
  return {
    can_raise: true, is_admin_override: false, open_request: null, employee: EMPLOYEE, department: "Delivery", current_position: "Software Engineer",
    current_position_since: "2020-01-01", reporting_manager: MANAGER, draft: null, max_backdate_days: 90, max_days_ahead: 365,
    change_types: [{ value: "promotion", label: "Promotion" }, { value: "demotion", label: "Demotion" }], ...over,
  };
}

export const SAMPLE_OPTIONS: PositionChangeOptions = {
  positions: [
    { id: "seat-1", title: "Senior Engineer", seat_name: "Senior Engineer", grade: "L3", org_unit_id: "unit-1", org_unit_name: "Platform", can_manage_team: false },
    { id: "seat-2", title: "Team Lead", seat_name: "Team Lead", grade: "L4", org_unit_id: "unit-2", org_unit_name: "Support", can_manage_team: true },
  ],
  org_units: [{ id: "unit-1", name: "Platform" }, { id: "unit-2", name: "Support" }],
  managers: [MANAGER],
};

export function sampleHistoryRow(over: Partial<PositionHistoryRow> = {}): PositionHistoryRow {
  return {
    id: "history-1", request_number: "PCR-2026-0001", previous_position: "Software Engineer", new_position: "Senior Engineer",
    previous_department: "Delivery", new_department: "Platform", change_type: "promotion", change_type_display: "Promotion",
    requested_by_name: MANAGER.name, decided_by_name: HR.name, requested_at: "2026-12-18T09:00:00Z", decided_at: "2026-12-20T09:00:00Z",
    effective_date: "2026-12-20", reason: "Ready for more responsibility", final_status: "approved", final_status_display: "Approved", is_scheduled: false, ...over,
  };
}
