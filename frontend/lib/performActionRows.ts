// The two summaries the "Perform an action" modal shows: what the chosen action changes (BEFORE → AFTER) and the employee's
// details it leaves alone.

import { tr } from "@/lib/i18n/tr";
import { formatRecordDate } from "@/lib/performAction";
import { reportingManagerDisplay, statusBadgeLabel, type Employee, type FieldOption } from "@/app/dashboard/employees/_data";
import type {
  ActionHistoryRow, EmployeeDetailSnapshot, FieldDiffRow,
} from "@/app/dashboard/employees/_components/PerformActionFields/types";
import type { PerformActionValues } from "@/hooks/usePerformActionForm";

export interface PerformActionOptionLists {
  managerOptions: FieldOption[];
}

export interface PerformActionContext {
  employee: Employee;
  detail: EmployeeDetailSnapshot | null;
  currentRecord: ActionHistoryRow | null;
  currentStatusLabel: string;
  currentManagerName: string | null;
}

const labelOf = (options: FieldOption[], value: string) => options.find(option => option.value === value)?.label ?? null;
const rupees = (amount: string) => `₹${Number(amount).toLocaleString("en-IN")}`;

/** The fields the chosen action may change; the "not changed" list leaves these out. */
export function changedFieldKeys(values: PerformActionValues): string[] {
  switch (values.actionType) {
    case "org_assignment": return ["dotted_line_manager", "branch", "work_location"];
    case "employment_type": return ["employee_type"];
    case "pay_change": return ["annual_ctc"];
    case "confirmation": return ["employment_status"];
    case "separation": return ["employment_status", "last_working_day"];
    default: return [];
  }
}

function orgAssignmentRows(values: PerformActionValues, options: PerformActionOptionLists, context: PerformActionContext): FieldDiffRow[] {
  const { detail } = context;
  return [
    { key: "dotted_line_manager", label: tr("Dotted-line manager"), before: detail?.dotted_line_manager?.name || tr("None"), after: labelOf(options.managerOptions, values.dottedLineManagerId) },
    { key: "branch", label: tr("Company Code"), before: detail?.branch || "—", after: values.branch || null },
    { key: "work_location", label: tr("Work location"), before: detail?.work_location || "—", after: values.workLocation || (values.branch ? tr("From the Company Code address") : null) },
  ];
}

function confirmationRows(values: PerformActionValues, context: PerformActionContext): FieldDiffRow[] {
  const isExtended = values.reason === "extended_probation";
  const status = { key: "employment_status", label: tr("Employee status"), before: tr(context.currentStatusLabel), after: isExtended ? null : tr("Confirmed") };
  if (values.reason !== "probation_completed") return [status];
  return [
    ...(context.currentStatusLabel === "Confirmed" ? [] : [status]),
    { key: "employee_type", label: tr("Employment type"), before: tr(context.employee.employeeType || "—"), after: tr("Permanent") },
    { key: "employee_id", label: tr("Employee ID"), before: context.employee.code || "—", after: tr("Permanent ID series") },
    { key: "annual_ctc", label: tr("Annual CTC"), before: "—", after: values.annualCtc ? rupees(values.annualCtc) : null },
  ];
}

/** BEFORE → AFTER rows for the chosen action; `after` is null while the field is still unchosen. */
export function buildDiffRows(values: PerformActionValues, options: PerformActionOptionLists, context: PerformActionContext): FieldDiffRow[] {
  const { annualCtc, effectiveFrom, lastWorkingDay } = values;
  switch (values.actionType) {
    case "org_assignment": return orgAssignmentRows(values, options, context);
    case "employment_type": return [{
      key: "employee_type", label: tr("Employment type"), before: tr(context.detail?.employee_type || context.employee.employeeType || "—"), after: values.employmentType ? tr(values.employmentType) : null,
    }];
    case "pay_change": return [{ key: "annual_ctc", label: tr("Annual CTC"), before: "—", after: annualCtc ? rupees(annualCtc) : null }];
    case "confirmation": return confirmationRows(values, context);
    case "separation": return [
      { key: "employment_status", label: tr("Employee status"), before: tr("Active"), after: tr("Notice Period") },
      { key: "notice_period_start", label: tr("Notice period starts"), before: tr("Not set"), after: effectiveFrom ? formatRecordDate(effectiveFrom) : null },
      { key: "last_working_day", label: tr("Last working day"), before: tr("Not set"), after: lastWorkingDay ? formatRecordDate(lastWorkingDay) : null },
    ];
    default: return [];
  }
}

/** The employee's details the chosen action does not change (all of them before an action is chosen). */
export function buildNotChangedRows(values: PerformActionValues, context: PerformActionContext): { label: string; value: string }[] {
  const { employee, detail, currentRecord, currentManagerName } = context;
  const orgUnitLabel = employee.orgUnitName
    ? (employee.orgUnitParentName ? `${employee.orgUnitName} › ${employee.orgUnitParentName}` : employee.orgUnitName)
    : (employee.department || "—");
  const changed = changedFieldKeys(values);
  const rows = [
    { key: "position", label: tr("Position"), value: employee.designation || "—" },
    { key: "org_unit", label: tr("Org unit"), value: orgUnitLabel },
    { key: "employee_type", label: tr("Employment type"), value: tr(detail?.employee_type || employee.employeeType || "—") },
    { key: "work_location", label: tr("Work location"), value: detail?.work_location || employee.location || "—" },
    { key: "reporting_manager", label: tr("Reporting manager"), value: reportingManagerDisplay(currentManagerName, employee.noManagerByDesign) },
    { key: "employment_status", label: tr("Status"), value: tr(statusBadgeLabel(employee)) },
    { key: "record_range", label: tr("Current record"), value: currentRecord ? `${formatRecordDate(currentRecord.effective_from)} → ${formatRecordDate(currentRecord.effective_to)}` : "—" },
  ];
  return rows
    .filter(row => row.key === "record_range" || !changed.includes(row.key))
    .map(row => ({ label: row.label, value: row.value }));
}
