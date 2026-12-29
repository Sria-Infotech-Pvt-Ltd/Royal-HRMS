// Pure rules behind the Position Change screens: list addresses and sorting, the request form's values and first checks, and how a
// status looks. The server repeats every check and decides who may do what; nothing here grants anything.

import { API } from "@/lib/api/endpoints";
import type {
  PositionChangeDetail, PositionChangeFilters, PositionChangeFormData, PositionChangeScope, PositionChangeSeat, PositionChangeSortField,
  PositionChangeStatus, PositionChangeValues,
} from "@/types/positionChange";

export const POSITION_CHANGES_PATH = "/dashboard/position-changes";
export const POSITION_CHANGES_PAGE_SIZE = 20;
/** Shorter than the request list, so the requests below it stay in reach. */
export const POSITION_CHANGE_TEAM_PAGE_SIZE = 10;
/** The limits of apps/accounts/services_position_change_rules.py and models_position_change.py. */
export const MAX_REASON_LENGTH = 1000;
export const MAX_COMMENTS_LENGTH = 2000;
export const MAX_DOCUMENTS = 5;

export const STATUS_LABELS: Record<PositionChangeStatus, string> = {
  draft: "Draft",
  pending_hr: "Pending HR Approval",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

/** The `.chip` colour of each status ("" is the neutral grey). */
export const STATUS_CHIPS: Record<PositionChangeStatus, string> = { draft: "", pending_hr: "warn", approved: "ok", rejected: "crit", cancelled: "" };

/** Status filters in the order they are shown. Only the raiser ever sees a draft. */
export const STATUS_FILTERS: Record<PositionChangeScope, PositionChangeStatus[]> = {
  approvals: ["pending_hr", "approved", "rejected", "cancelled"],
  mine: ["draft", "pending_hr", "approved", "rejected", "cancelled"],
};

export const NO_FILTERS: PositionChangeFilters = { status: "", search: "", department: "", requested_from: "", requested_to: "" };

export interface PositionChangeSort { field: PositionChangeSortField; isDescending: boolean }

export const NEWEST_FIRST: PositionChangeSort = { field: "submitted_at", isDescending: true };

/** Clicking a column sorts by it; clicking it again turns the order round. Dates start with the newest. */
export function nextSort(current: PositionChangeSort, field: PositionChangeSortField): PositionChangeSort {
  if (current.field === field) return { field, isDescending: !current.isDescending };
  return { field, isDescending: field === "submitted_at" || field === "effective_date" };
}

/** The list address for these filters (typed text is trimmed, empty filters are left out). */
export function positionChangesUrl(scope: PositionChangeScope, filters: PositionChangeFilters, sort: PositionChangeSort, page: number): string {
  const query = new URLSearchParams({ scope, page: String(page), page_size: String(POSITION_CHANGES_PAGE_SIZE), sort: `${sort.isDescending ? "-" : ""}${sort.field}` });
  for (const [name, value] of Object.entries(filters)) {
    if (value.trim()) query.set(name, value.trim());
  }
  return `${API.positionChanges.list}?${query.toString()}`;
}

/** The address of my team for this search text. */
export function positionChangeTeamUrl(search: string, page: number): string {
  const query = new URLSearchParams({ page: String(page), page_size: String(POSITION_CHANGE_TEAM_PAGE_SIZE) });
  if (search.trim()) query.set("search", search.trim());
  return `${API.positionChanges.team}?${query.toString()}`;
}

/** ISO date `days` away from `iso`. */
export function shiftDate(iso: string, days: number): string {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

/** Today as YYYY-MM-DD in the person's own time zone. */
export function todayIso(now: Date = new Date()): string {
  return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
}

/** The earliest and latest effective date the form accepts: inside the company's limits and after the current position began. */
export function effectiveDateLimits(form: PositionChangeFormData, today: string): { min: string; max: string } {
  const earliest = shiftDate(today, -form.max_backdate_days);
  const afterCurrent = form.current_position_since ? shiftDate(form.current_position_since, 1) : earliest;
  return { min: afterCurrent > earliest ? afterCurrent : earliest, max: shiftDate(today, form.max_days_ahead) };
}

const EMPTY_VALUES: PositionChangeValues = {
  new_position: "", new_org_unit: "", new_reporting_manager: "", change_type: "", effective_date: "", reason: "", comments: "", override_reason: "",
};

/** The form as it opens: the saved draft, or empty fields. */
export function valuesFromDraft(draft: PositionChangeDetail | null): PositionChangeValues {
  if (!draft) return EMPTY_VALUES;
  return {
    new_position: draft.new_position_id ?? "", new_org_unit: draft.new_org_unit_id ?? "", new_reporting_manager: draft.new_reporting_manager?.id ?? "",
    change_type: draft.change_type, effective_date: draft.effective_date ?? "", reason: draft.reason, comments: draft.comments,
    override_reason: draft.override_reason,
  };
}

/** What POST /position-changes/ takes: not chosen is null for a record or a date, and an empty text otherwise. */
export function draftPayload(employeeCode: string, values: PositionChangeValues): Record<string, string | null> {
  return {
    employee: employeeCode,
    new_position: values.new_position || null,
    new_org_unit: values.new_org_unit || null,
    new_reporting_manager: values.new_reporting_manager || null,
    effective_date: values.effective_date || null,
    change_type: values.change_type,
    reason: values.reason.trim(),
    comments: values.comments.trim(),
    override_reason: values.override_reason.trim(),
  };
}

/** {field: English message} for the mandatory fields that are still empty. */
export function missingFields(values: PositionChangeValues, isAdminOverride: boolean): Record<string, string> {
  const missing: Record<string, string> = {};
  if (!values.new_position) missing.new_position = "Choose the new position.";
  if (!values.change_type) missing.change_type = "Choose the change type.";
  if (!values.effective_date) missing.effective_date = "Enter the effective date.";
  if (!values.reason.trim()) missing.reason = "Enter the reason for the change.";
  if (isAdminOverride && !values.override_reason.trim()) missing.override_reason = "Say why this is raised by an administrator.";
  return missing;
}

/** Applies one edit. A position belongs to one department, so choosing either keeps the other in step; a position that manages a
 *  team has no reporting manager, so a chosen one is cleared. */
export function withEdit(values: PositionChangeValues, field: keyof PositionChangeValues, value: string, seats: PositionChangeSeat[]): PositionChangeValues {
  const next = { ...values, [field]: value };
  if (field === "new_org_unit" && value && seats.find(seat => seat.id === values.new_position)?.org_unit_id !== value) next.new_position = "";
  if (field === "new_position") {
    const seat = seats.find(candidate => candidate.id === value);
    if (seat) next.new_org_unit = seat.org_unit_id;
    if (seat?.can_manage_team) next.new_reporting_manager = "";
  }
  return next;
}

/** Position choices for the chosen department (every department while none is chosen). */
export function seatOptions(seats: PositionChangeSeat[], orgUnitId: string): { value: string; label: string }[] {
  return seats
    .filter(seat => !orgUnitId || seat.org_unit_id === orgUnitId)
    .map(seat => ({ value: seat.id, label: [seat.title, seat.grade, orgUnitId ? "" : seat.org_unit_name].filter(Boolean).join(" · ") }));
}
