"use client";

import { useT } from "@/hooks/useI18n";
import { formatPayAmount } from "@/lib/formatMoney";
import type { EligibleEmployee } from "@/types/payroll";
import "./payrollTable.css";

interface Props {
  employees: EligibleEmployee[];
  /** Omitted when the list is read-only (salaries already calculated): no checkboxes. */
  selection?: {
    isSelected: (code: string) => boolean;
    isAllShownSelected: boolean;
    toggle: (code: string) => void;
    toggleAllShown: () => void;
  };
}

export default function PayrollEmployeesTable({ employees, selection }: Props) {
  const t = useT();
  return (
    <div className="table-wrap" style={{ maxHeight: 460, overflowY: "auto" }}>
      <table className="pr-cards" style={{ fontVariantNumeric: "tabular-nums" }}>
        <thead style={{ position: "sticky", top: 0, zIndex: 1 }}>
          <tr>
            {selection && (
              <th style={{ width: 40 }}>
                <input type="checkbox" checked={selection.isAllShownSelected} onChange={selection.toggleAllShown} aria-label={t("Select All")} />
              </th>
            )}
            <th>{t("Employee")}</th>
            <th>{t("Department")}</th>
            <th>{t("Company Code")}</th>
            <th style={{ textAlign: "right" }}>{t("Annual CTC")}</th>
          </tr>
        </thead>
        <tbody>
          {employees.map(employee => {
            const isSelected = selection?.isSelected(employee.employee_id) ?? true;
            return (
              <tr
                key={employee.employee_id}
                onClick={selection ? () => selection.toggle(employee.employee_id) : undefined}
                style={{ cursor: selection ? "pointer" : "default", opacity: isSelected ? 1 : 0.55 }}
              >
                {selection && (
                  <td data-cell="select" onClick={event => event.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => selection.toggle(employee.employee_id)}
                      aria-label={employee.full_name}
                    />
                  </td>
                )}
                <td data-cell="name">
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{employee.full_name}</div>
                  <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{employee.employee_id}</div>
                </td>
                <td data-label={t("Department")} style={{ fontSize: 13 }}>
                  {employee.department || "—"}
                  {employee.designation && <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{employee.designation}</div>}
                </td>
                <td data-label={t("Company Code")} style={{ fontSize: 13 }}>{employee.branch || "—"}</td>
                <td data-label={t("Annual CTC")} style={{ textAlign: "right", fontWeight: 600 }}>{employee.annual_ctc ? formatPayAmount(employee.annual_ctc) : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
