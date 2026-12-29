"use client";

// One value of the directory table. The standard columns keep their own look (org unit over its parent, "Last day ...");
// every other chosen field is shown by its kind.

import { useT } from "@/hooks/useI18n";
import { formatDateSlash } from "@/lib/formatDate";
import { formatPayAmount } from "@/lib/formatMoney";
import type { DirectoryField } from "@/types/employeeDirectory";
import { directoryStatusLabel, reportingManagerDisplay, type Employee } from "../_data";
import DirectoryStatusCell from "./DirectoryStatusCell";

const PAY_COLUMNS = new Set(["annual_ctc", "monthly_ctc", "annual_variable_pay"]);

// The Employee Directory reference shows dd/mm/yyyy, so the table (like its drawer) uses the slash style.
function slashDate(iso: string | null | undefined): string {
  return formatDateSlash(iso) || "—";
}

const None = () => <span style={{ color: "var(--faint)" }}>—</span>;

interface Props {
  column: string;
  label: string;
  field: DirectoryField | undefined;
  employee: Employee;
  canEdit: boolean;
  onChanged: () => void;
}

function ReportingManager({ employee: e }: { employee: Employee }) {
  const t = useT();
  if (directoryStatusLabel(e) === "Notice Period" || e.status === "inactive") {
    return <span className="mgr" style={{ color: "var(--crit)", fontStyle: "italic" }}>{t("Last day {date}", { date: slashDate(e.lastWorkingDay) })}</span>;
  }
  if (e.reportingManagerName) return <span className="mgr" style={{ color: "var(--ink)" }}>{e.reportingManagerName}</span>;
  return <span className="mgr none">{reportingManagerDisplay(e.reportingManagerName, e.noManagerByDesign)}</span>;
}

function ChosenValue({ column, field, employee }: Pick<Props, "column" | "field" | "employee">) {
  const t = useT();
  const value = employee.columnValues?.[column];
  if (value === undefined || value === "") return <None />;
  if (typeof value === "boolean") return <>{value ? t("Yes") : t("No")}</>;
  if (PAY_COLUMNS.has(column)) return <>{formatPayAmount(value)}</>;
  const text = String(value);
  if (field?.kind === "date") {
    const date = formatDateSlash(text);      // several dates in one cell arrive as text, which may wrap
    return date ? <span className="dir-date">{date}</span> : <>{text}</>;
  }
  return <span className="dir-text" title={text}>{field?.kind === "choice" ? t(text) : text}</span>;
}

export default function DirectoryCell({ column, label, field, employee: e, canEdit, onChanged }: Props) {
  const t = useT();
  if (column === "status") return <div data-label={label}><DirectoryStatusCell employee={e} canEdit={canEdit} onChanged={onChanged} /></div>;
  if (column === "department") {
    return (
      <div data-label={label} className="dept whitespace-nowrap">
        <div className="text-[13.5px] font-semibold" style={{ color: "var(--ink)" }}>{e.orgUnitName || e.department || "—"}</div>
        {e.orgUnitParentName && <div className="u">{e.orgUnitParentName}</div>}
      </div>
    );
  }
  if (column === "reporting_manager") return <div data-label={label} className="text-[13px] whitespace-nowrap"><ReportingManager employee={e} /></div>;
  if (column === "date_of_joining") return <div data-label={label} className="text-[13px] whitespace-nowrap" style={{ color: "var(--muted)" }}><span className="dir-date">{slashDate(e.dateOfJoining)}</span></div>;
  return (
    <div data-label={label} className="text-[13px] whitespace-nowrap" style={{ color: "var(--ink)" }}>
      {column === "designation" ? e.designation || "—"
        : column === "branch" ? e.location || <None />
          // Employment type (Permanent, Contract...): kept apart from the Status column and from probation.
          : column === "employee_type" ? (e.employeeType ? t(e.employeeType) : <span style={{ color: "var(--faint)" }}>{t("Not assigned")}</span>)
            : <ChosenValue column={column} field={field} employee={e} />}
    </div>
  );
}
