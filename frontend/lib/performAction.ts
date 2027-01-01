// The "Perform an action" modal's checks and its save. Each action goes to its own endpoint: the employment type, Company Code and work
// location become an employment change with a reason and an effective date, Pay change adds a salary revision, Confirmation and
// Separation use their own endpoints, and a Reporting Manager's submission becomes a pending action request instead. A position or
// department is never changed here: that goes through a position change request (components/positionChange).

import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { formatDateSlash } from "@/lib/formatDate";
import type { TranslateParams } from "@/lib/i18n/translate";
import type { PerformActionValues } from "@/hooks/usePerformActionForm";

type Translate = (text: string, params?: TranslateParams) => string;

/** Today as YYYY-MM-DD, the modal's default "Effective from". */
export function performActionToday(): string {
  return new Date().toISOString().slice(0, 10);
}

export function dayBefore(iso: string): string {
  if (!iso) return "—";
  const date = new Date(iso);
  date.setDate(date.getDate() - 1);
  return date.toISOString().slice(0, 10);
}

/** A record date as DD/MM/YYYY; the open-ended end date shows as 31/12/9999. */
export function formatRecordDate(iso: string): string {
  if (!iso || iso === "9999-12-31") return "31/12/9999";
  return formatDateSlash(iso);
}

/** What is missing or wrong before the action can be applied, or "" when it is ready. */
export function validatePerformAction(values: PerformActionValues, currentStatusLabel: string, t: Translate): string {
  const { actionType, reason, effectiveFrom, dottedLineManagerId, workLocation, branch, annualCtc } = values;
  if (!actionType) return t("Select an action type.");
  if (!reason && actionType !== "separation") return t("Select a reason.");
  if (!effectiveFrom) return t("Effective from is required.");
  if (actionType === "org_assignment" && !dottedLineManagerId && !workLocation.trim() && !branch) return t("Choose a dotted-line manager, a Company Code or a work location.");
  if (actionType === "employment_type" && !values.employmentType) return t("Select the new employment type.");
  if (actionType === "employment_type" && reason === "other" && !values.reasonNote.trim()) return t("Enter the reason for this change.");
  if (actionType === "pay_change" && !annualCtc) return t("Annual CTC is required.");
  // "Probation completed" also makes somebody permanent who is only marked confirmed; the server decides whether anything is left to do.
  if (actionType === "confirmation" && reason !== "probation_completed" && currentStatusLabel === "Confirmed") return t("This employee is already confirmed.");
  if (actionType === "separation") {
    if (!values.separationType) return t("Select a separation type.");
    if (!values.lastWorkingDay) return t("Last working day is required.");
    if (!values.separationConfirmed) return t("Confirm the authorisation checkbox before applying.");
  }
  return "";
}

interface SubmitArgs {
  employeeCode: string;
  /** The employee's database id, needed for salary revisions; null until their detail has loaded. */
  employeeUuid: string | null;
  values: PerformActionValues;
  raisesRequest: boolean;
}

/** Stores a protected detail. Returns the server's message when the change waits for its date, otherwise "". */
async function changeEmployment(employeeCode: string, values: PerformActionValues, change: Record<string, string>): Promise<string> {
  const { data } = await clientApi.post<{ message: string; data: { is_applied: boolean } }>(API.employees.employmentChanges(employeeCode), {
    ...change, reason: values.reason, reason_note: values.reasonNote.trim(), effective_date: values.effectiveFrom,
  });
  return data.data.is_applied ? "" : data.message;
}

/** The manager goes first: if the second change is refused, pressing Apply again repeats the first one without any effect. */
async function assignOrg(employeeCode: string, values: PerformActionValues): Promise<string> {
  const { dottedLineManagerId, branch, workLocation, effectiveFrom, reason } = values;
  if (dottedLineManagerId) {
    await clientApi.put(API.employees.detail(employeeCode), { dotted_line_manager_id: dottedLineManagerId, effective_date: effectiveFrom, reason });
  }
  if (!branch && !workLocation.trim()) return "";
  return changeEmployment(employeeCode, values, { change: "org_assignment", branch, work_location: workLocation.trim() });
}

/** Sends the action. Returns a message when it was stored but waits for its date. Throws the API error so the modal can show it. */
export async function submitPerformAction({ employeeCode, employeeUuid, values, raisesRequest }: SubmitArgs): Promise<string> {
  const { actionType, reason, effectiveFrom, annualCtc, workLocation } = values;
  if (raisesRequest) {
    await clientApi.post(API.employees.actionRequests(employeeCode), {
      action_type: actionType, reason, effective_from: effectiveFrom,
      annual_ctc: annualCtc || undefined, work_location: workLocation || undefined,
    });
  } else if (actionType === "org_assignment") {
    return assignOrg(employeeCode, values);
  } else if (actionType === "employment_type") {
    return changeEmployment(employeeCode, values, { change: "employment_type", employee_type: values.employmentType });
  } else if (actionType === "pay_change" && employeeUuid) {
    await clientApi.post(API.payroll.employeeSalary, { employee: employeeUuid, annual_ctc: annualCtc, effective_from: effectiveFrom, reason });
  } else if (actionType === "confirmation") {
    await clientApi.post(API.employees.confirm(employeeCode), { effective_date: effectiveFrom, reason });
  } else if (actionType === "separation") {
    await clientApi.post(API.separation.list, {
      employee_id: employeeCode, separation_type: values.separationType, request_date: effectiveFrom,
      proposed_last_working_day: values.lastWorkingDay,
    });
  }
  return "";
}
