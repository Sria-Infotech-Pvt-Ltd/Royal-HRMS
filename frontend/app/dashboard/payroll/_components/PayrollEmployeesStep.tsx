"use client";

// Run Payroll step between Approval and Earn. & Deduct.: the employees this payroll calculates. Only employees with a
// CTC are listed (nobody else can be paid); the rest are named in a notice so HR sees who is left out and why.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { usePayrollEmployeeSelection } from "@/hooks/usePayrollEmployeeSelection";
import type { PayrollEmployeeSelection } from "@/types/payroll";
import PayrollEmployeesTable from "./PayrollEmployeesTable";

interface Props {
  cycleId: string;
  selection: PayrollEmployeeSelection | null;
  onSelectionChange: (selection: PayrollEmployeeSelection) => void;
  onNext: () => void;
  onBack: () => void;
}

export default function PayrollEmployeesStep({ cycleId, selection, onSelectionChange, onNext, onBack }: Props) {
  const t = useT();
  const list = usePayrollEmployeeSelection(cycleId, selection, onSelectionChange);
  const [isWithoutCtcOpen, setIsWithoutCtcOpen] = useState(false);
  // A search that finds someone without a CTC shows them, so "not in the list" is never a mystery.
  const isWithoutCtcShown = isWithoutCtcOpen || (list.search.trim() !== "" && list.shownWithoutCtc.length > 0);
  const canContinue = list.isCalculated || list.selectedCount > 0;

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <i className="ti ti-users" /> {t("Employees")}
          {!list.loading && !list.isCalculated && (
            <span className="badge badge-info" style={{ marginLeft: 10 }}>
              {t("Selected: {selected} of {total} employees", { selected: list.selectedCount, total: list.total })}
            </span>
          )}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ position: "relative" }}>
            <i className="ti ti-search" style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--on-variant)", fontSize: 14 }} />
            <input
              type="text"
              className="field-input"
              placeholder={t("Search employees…")}
              aria-label={t("Search employees")}
              value={list.search}
              onChange={event => list.setSearch(event.target.value)}
              style={{ paddingLeft: 32, width: 240 }}
            />
          </div>
          <button className="btn btn-ghost btn-sm" type="button" onClick={list.refetch} title={t("Refresh")} aria-label={t("Refresh")}>
            <i className="ti ti-refresh" />
          </button>
        </div>
      </div>

      {list.isCalculated && (
        <div className="alert alert-info" style={{ margin: "12px 20px 0" }}>
          <i className="ti ti-info-circle" />
          <span>{t("Salaries are already calculated for this cycle. Recompute on the next step recalculates everyone with a CTC.")}</span>
        </div>
      )}

      {list.withoutCtcCount > 0 && (
        <div className="alert alert-warn" style={{ margin: "12px 20px 0", alignItems: "flex-start" }}>
          <i className="ti ti-alert-triangle" />
          <div style={{ flex: 1 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
              <span>{t("{count} not included — no CTC configured. Set it in Payroll → Salary Setup to include them.", { count: list.withoutCtcCount })}</span>
              <button className="btn btn-ghost btn-sm" type="button" onClick={() => setIsWithoutCtcOpen(open => !open)} aria-expanded={isWithoutCtcShown}>
                {isWithoutCtcShown ? t("Hide") : t("Show")}
              </button>
            </div>
            {isWithoutCtcShown && (
              <div style={{ marginTop: 6, fontSize: 12 }}>
                {list.shownWithoutCtc.map(employee => `${employee.full_name} (${employee.employee_id})`).join(", ") || "—"}
              </div>
            )}
          </div>
        </div>
      )}

      {list.error && <div className="alert alert-error" role="alert" style={{ margin: "12px 20px 0" }}><i className="ti ti-alert-circle" /> {list.error}</div>}

      {list.loading ? (
        <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)" }}><i className="ti ti-loader-2 animate-spin" /> {t("Loading…")}</div>
      ) : list.shown.length === 0 ? (
        <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>{t("No employees found.")}</div>
      ) : (
        <div style={{ marginTop: 12 }}>
          <PayrollEmployeesTable employees={list.shown} selection={list.isCalculated ? undefined : list} />
        </div>
      )}

      {!list.loading && !list.isCalculated && list.total > 0 && list.selectedCount === 0 && (
        <div className="alert alert-warn" style={{ margin: "12px 20px 0" }}>
          <i className="ti ti-alert-triangle" />
          <span>{t("Select at least one employee to process.")}</span>
        </div>
      )}

      <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", marginTop: 12, display: "flex", justifyContent: "flex-end", gap: 10 }}>
        <button className="btn btn-ghost" type="button" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        <button className="btn btn-filled" type="button" onClick={onNext} disabled={!canContinue}>
          {t("Continue")} <i className="ti ti-arrow-right" />
        </button>
      </div>
    </div>
  );
}
