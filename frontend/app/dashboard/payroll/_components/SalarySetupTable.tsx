"use client";

import type { SalarySetupRow } from "@/types/salarySetup";
import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import "./payrollTable.css";

const formatRupees = (amount: number | string) => `₹${Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;

interface Props {
  rows: SalarySetupRow[];
  onEdit: (row: SalarySetupRow) => void;
  /** Opens the employee's past and coming salaries; offered when there is more than the one shown. */
  onShowHistory: (row: SalarySetupRow) => void;
  /** Asks to include the employee in payroll or leave them out; omitted when the viewer may not change it. */
  onTogglePayrollActive?: (row: SalarySetupRow) => void;
}

function rowStyle(row: SalarySetupRow) {
  if (!row.payroll_active) return { background: "var(--bg-mid)", color: "var(--on-variant)" };
  return row.state === "missing" ? { background: "var(--warn-c)" } : undefined;
}

export default function SalarySetupTable({ rows, onEdit, onShowHistory, onTogglePayrollActive }: Props) {
  const t = useT();
  return (
    <div className="table-wrap">
      <table className="pr-cards">
        <thead>
          <tr>
            <th>{t("Employee")}</th>
            <th>{t("Org Unit")}</th>
            <th>{t("Company Code")}</th>
            <th style={{ textAlign: "right" }}>{t("Annual CTC")}</th>
            <th style={{ textAlign: "right" }}>{t("Monthly CTC")}</th>
            <th>{t("Effective From")}</th>
            <th>{t("Structure")}</th>
            <th>{t("Payroll")}</th>
            <th>{t("Status")}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map(row => (
            <tr key={row.uuid} style={rowStyle(row)}>
              <td data-cell="name">
                <div style={{ fontWeight: 600, fontSize: 13 }}>{row.full_name}</div>
                <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{row.employee_id}</div>
              </td>
              <td data-label={t("Org Unit")} style={{ fontSize: 13 }}>{row.department || "—"}</td>
              <td data-label={t("Company Code")} style={{ fontSize: 13 }}>{row.branch || "—"}</td>
              <td data-label={t("Annual CTC")} style={{ textAlign: "right", fontWeight: 600 }}>
                {row.salary ? formatRupees(row.salary.annual_ctc) : <span style={{ color: "var(--warn)", fontSize: 12 }}>{t("Not set")}</span>}
                {(row.salary_record_count ?? 0) > 1 && (
                  <div>
                    <button type="button" onClick={() => onShowHistory(row)}
                      style={{ background: "none", border: "none", padding: 0, cursor: "pointer", fontSize: 11, fontWeight: 500, color: "var(--primary)", whiteSpace: "nowrap" }}>
                      <i className="ti ti-history" aria-hidden /> {t("Salary history ({count})", { count: row.salary_record_count ?? 0 })}
                    </button>
                  </div>
                )}
              </td>
              <td data-label={t("Monthly CTC")} style={{ textAlign: "right", fontSize: 13, color: "var(--on-variant)" }}>{row.salary ? formatRupees(row.salary.monthly_ctc) : "—"}</td>
              <td data-label={t("Effective From")} style={{ fontSize: 12, color: "var(--on-variant)" }}>{formatDate(row.salary?.effective_from, "/") || "—"}</td>
              <td data-label={t("Structure")} style={{ fontSize: 12, color: "var(--on-variant)" }}>{row.salary?.structure_name ?? (row.salary ? t("Default") : "—")}</td>
              <td data-label={t("Payroll")} style={{ fontSize: 12 }}>
                {!row.payroll_active ? (
                  <span style={{ color: "var(--on-variant)" }}><i className="ti ti-ban" /> {row.blockers[0]}</span>
                ) : row.payroll_ready ? (
                  <span style={{ color: "var(--success)", fontWeight: 600 }}><i className="ti ti-circle-check" /> {t("Ready")}</span>
                ) : (
                  <span style={{ color: "var(--warn)" }} title={row.blockers.join("; ")}>
                    <i className="ti ti-alert-triangle" /> {row.blockers[0] ?? t("Not ready")}{row.blockers.length > 1 ? ` +${row.blockers.length - 1}` : ""}
                  </span>
                )}
              </td>
              <td data-label={t("Status")}>
                <button
                  type="button"
                  className={`badge ${row.payroll_active ? "badge-success" : "badge-neutral"}`}
                  style={{ border: "none", cursor: onTogglePayrollActive ? "pointer" : "default" }}
                  disabled={!onTogglePayrollActive}
                  onClick={() => onTogglePayrollActive?.(row)}
                  aria-pressed={row.payroll_active}
                  title={onTogglePayrollActive ? (row.payroll_active
                    ? t("Click to deactivate {name}", { name: row.full_name })
                    : t("Click to activate {name}", { name: row.full_name })) : undefined}
                >
                  {row.payroll_active ? t("Active") : t("Inactive")}
                </button>
              </td>
              <td data-cell="actions" style={{ whiteSpace: "nowrap" }}>
                <button className="btn btn-ghost btn-sm" type="button" onClick={() => onEdit(row)}>
                  <i className={`ti ${row.salary ? "ti-edit" : "ti-plus"}`} />{" "}{row.salary ? t("Edit") : t("Assign")}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
