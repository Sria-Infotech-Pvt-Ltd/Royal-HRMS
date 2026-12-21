"use client";

// The Admin Changed Employee Passwords table: one row per employee, the most recent change first. It grows with its rows (the
// page scrolls, not the table) and turns into one card per employee where the columns would not fit (directory-theme.css,
// .pwd-page).

import LoadingState from "@/components/LoadingState";
import { useT } from "@/hooks/useI18n";
import { formatDateTime } from "@/lib/formatDate";
import type { EmployeePasswordRow } from "@/types/passwordManagement";
import NewPasswordCell from "./NewPasswordCell";

const COLUMNS = ["Employee", "Branch", "Department", "Employee Type", "New Password", "Last Updated", "Actions"];

interface RowActions {
  onChangePassword: (row: EmployeePasswordRow) => void;
  onShowHistory: (row: EmployeePasswordRow) => void;
}

interface Props extends RowActions {
  rows: EmployeePasswordRow[];
  loading: boolean;
  error: string | null;
  /** Whether any filter is on, so an empty list says which of the two it is: no match, or no change made yet. */
  isFiltered: boolean;
  onRetry: () => void;
}

export default function PasswordChangeTable({ rows, loading, error, isFiltered, onRetry, ...actions }: Props) {
  const t = useT();
  if (loading && rows.length === 0) return <div className="tbl-wrap"><LoadingState /></div>;
  if (error) {
    return (
      <div className="tbl-wrap pwd-note">
        <p role="alert" style={{ color: "var(--crit)" }}>{t(error)}</p>
        <button type="button" className="rvbtn" onClick={onRetry}>{t("Retry")}</button>
      </div>
    );
  }
  if (rows.length === 0) {
    const reason = isFiltered ? t("No employees match your filters.") : t("No administrator has changed an employee's password yet.");
    return <div className="tbl-wrap pwd-note"><p role="status">{reason}</p></div>;
  }
  return (
    <div className="tbl-wrap" role="table" aria-label={t("Admin Changed Employee Passwords")}>
      <div className="tbl-h grid-cols-pwd" role="row">
        {COLUMNS.map(column => <div key={column} role="columnheader">{t(column)}</div>)}
      </div>
      <div className="rows" role="rowgroup">
        {rows.map(row => <PasswordChangeTableRow key={row.employee} row={row} {...actions} />)}
      </div>
    </div>
  );
}

function PasswordChangeTableRow({ row, onChangePassword, onShowHistory }: RowActions & { row: EmployeePasswordRow }) {
  const t = useT();
  const unavailable = row.is_active ? t("You cannot change your own password here.") : t("Employee exited");
  return (
    <div className="tr grid-cols-pwd" role="row">
      <div role="cell" className="pwd-who">
        <div className="pwd-main">{row.employee_name}</div>
        <div className="pwd-sub">{row.employee_code}</div>
      </div>
      <div role="cell" data-label={t("Branch")}>{row.branch || "—"}</div>
      <div role="cell" data-label={t("Department")}>{row.department || "—"}</div>
      <div role="cell" data-label={t("Employee Type")}>{row.employee_type ? t(row.employee_type) : t("Not assigned")}</div>
      <div role="cell" data-label={t("New Password")}><NewPasswordCell row={row} /></div>
      <div role="cell" data-label={t("Last Updated")}>
        {formatDateTime(row.changed_at)}
        <div className="pwd-sub">{row.changed_by_name || "—"}</div>
      </div>
      <div role="cell" className="pwd-actions">
        <button className="rvbtn" type="button" disabled={!row.can_change_password} onClick={() => onChangePassword(row)}
          title={row.can_change_password ? undefined : unavailable} aria-label={t("Change password of {name}", { name: row.employee_name })}>
          <i className="ti ti-key" aria-hidden /> <span>{t("Change Password")}</span>
        </button>
        <button className="rvbtn ghost" type="button" onClick={() => onShowHistory(row)}
          title={t("View History")} aria-label={t("Password change history of {name}", { name: row.employee_name })}>
          <i className="ti ti-history" aria-hidden />
        </button>
      </div>
    </div>
  );
}
