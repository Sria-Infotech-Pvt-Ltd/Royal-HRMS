import { tr } from "@/lib/i18n/tr";

// Shared types for the "Perform an action" modal and its per-action-type
// field subcomponents (kept in one place so the five field components and
// the orchestrator all agree on the same shapes).

export type ActionType =
  | "org_assignment" | "employment_type" | "pay_change" | "confirmation" | "separation";

export interface ReasonOption {
  value: string;
  label: string;
}

/** GET /employees/{code}/ 's response shape — only the fields this modal reads. */
export interface EmployeeDetailSnapshot {
  id: string;
  uuid: string;
  position_id: string | null;
  org_unit_id: string | null;
  designation: string;
  department: string;
  branch: string;
  work_location: string;
  employment_status: string;
  employee_type?: string;
  reporting_manager: { id: string; uuid: string | null; name: string } | null;
  dotted_line_manager?: { uuid: string | null; name: string | null } | null;
}

/** One row from GET /employees/{code}/action-history/ — used only for the
 * subtitle's "current record runs X to Y" — real data, not invented. */
export interface ActionHistoryRow {
  effective_from: string;
  effective_to: string;
  is_current: boolean;
}

/** One row this modal's "BEFORE → AFTER" and "not changed by this action"
 * sections render — built by the orchestrator per action type. */
export interface FieldDiffRow {
  key: string;
  label: string;
  before: string;
  after: string | null; // null = unchanged
}

// ── Reason option lists — new categorisation choices added for this modal,
// not previously defined anywhere in the codebase (mirrored 1:1 against the
// backend's accounts.views.CONFIRMATION_REASON_CHOICES
// so the value sent always matches what the API accepts). ──
export const ORG_ASSIGNMENT_REASONS: ReasonOption[] = [
  { value: "team_restructuring", label: "Team restructuring" },
  { value: "manager_change",     label: "Manager change" },
  { value: "location_transfer",  label: "Location transfer" },
  { value: "department_change",  label: "Department change" },
  { value: "other",               label: "Other" },
];

/** The same keys as the server's KINDS["employment_type"].reasons (services_employment_change.py). */
export const EMPLOYMENT_TYPE_REASONS: ReasonOption[] = [
  { value: "contract_change",  label: "New or changed contract" },
  { value: "role_change",      label: "Role change" },
  { value: "employee_request", label: "Employee request" },
  { value: "correction",       label: "Correction of a wrong entry" },
  { value: "other",            label: "Other" },
];

// Pay change reuses the CtcRevisionReason enum SalaryTab.tsx already sends
// to POST /payroll/employee-salary/ — not a new list, see types/payroll.ts.
export const PAY_CHANGE_REASONS: ReasonOption[] = [
  { value: "promotion",         label: "Promotion" },
  { value: "increment",         label: "Annual increment" },
  { value: "market_correction", label: "Market correction" },
  { value: "other",             label: "Other" },
];

export const CONFIRMATION_REASONS: ReasonOption[] = [
  { value: "probation_completed", label: "Probation completed" },
  { value: "extended_probation",  label: "Extended probation" },
  { value: "other",                label: "Other" },
];

export const ACTION_LABELS: Record<ActionType, string> = {
  org_assignment:  "Org assignment",
  employment_type: "Employment type change",
  pay_change:      "Pay change",
  confirmation:    "Confirmation",
  separation:      "Separation",
};

// Real approval gate each action already requires today, mirrored from the
// permission/workflow this codebase actually enforces server-side (see each
// action's endpoint): Org assignment/Confirmation are gated by a
// single permission check with no queued approval step; Pay change likewise;
// Separation alone has a genuine multi-stage SeparationApprovalStage chain.
export function approvalRouteFor(
  action: ActionType, reportingManagerName: string | null, isManager: boolean, requiresApproval = false,
): string {
  // A user without direct-edit authority (a Reporting Manager) raises these
  // for approval instead — the real route enforced by
  // apps.accounts.services_personnel_actions.BASE_ROUTES. The manager's own
  // step is satisfied by raising it.
  if (requiresApproval) {
    switch (action) {
      case "org_assignment": return tr("Reporting manager (raises) → HR Business Partner.");
      case "pay_change":     return tr("HR Business Partner → Payroll Admin.");
      case "confirmation":   return tr("Reporting manager (raises) → HR Business Partner.");
      default: break;
    }
  }
  switch (action) {
    case "org_assignment":
      return reportingManagerName
        ? tr("Requires employees.edit — currently held by {name} or HR; no queued approval step exists for this action yet.", { name: reportingManagerName })
        : tr("Requires employees.edit; no queued approval step exists for this action yet.");
    case "employment_type":
      return tr("Requires employees.edit and employees.confirm. It is applied directly and recorded in the audit trail.");
    case "pay_change":
      return tr("Requires payroll.edit — typically an HR Business Partner or Payroll Admin; no queued approval step exists for this action yet.");
    case "confirmation":
      return tr("Requires employees.confirm — HR/Admin applies this directly, with the effective date and reason recorded in the audit trail.");
    case "separation":
      return isManager
        ? tr("HR, then Branch Admin (this employee is a manager, per the real separation approval chain).")
        : tr("Reporting manager, then HR (the real separation approval chain for this employee).")
    ;
    default:
      return "";
  }
}

export function reversibilityNote(action: ActionType): { text: string; tone: "purple" | "amber" } {
  switch (action) {
    case "org_assignment":
      return { tone: "purple", text: tr("Reversible. Record a further org assignment to move the employee back.") };
    case "employment_type":
      return { tone: "purple", text: tr("Reversible. Record a further change to set another employment type.") };
    case "pay_change":
      return { tone: "purple", text: tr("Reversible going forward, but any payroll run already processed on this record must be corrected through arrears.") };
    case "confirmation":
      return { tone: "amber", text: tr("This is a one-way transition from probation to confirmed/active. Verify the employee and effective date before applying.") };
    case "separation":
      return { tone: "amber", text: tr("Not reversible. Undoing a separation requires a fresh Hire action and a new employee record — the original number is not reissued.") };
  }
}
