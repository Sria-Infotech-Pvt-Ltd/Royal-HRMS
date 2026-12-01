"use client";

// Income and tax from a previous employer for the financial year (a mid-year joiner). Included in the tax projection.

import { useState } from "react";
import SearchableSelect from "@/components/SearchableSelect";
import { useEmployeeOptions, useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { PreviousIncome } from "@/types/payrollSetup";
import styles from "./setup.module.css";

interface PreviousIncomePanelProps { canEdit: boolean }

export default function PreviousIncomePanel({ canEdit }: PreviousIncomePanelProps) {
  const t = useT();
  const employees = useEmployeeOptions();
  const { rows, loading, refetch } = useSetupList<PreviousIncome>(API.payroll.setup.previousIncome);
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState({ employee: "", financial_year_start: String(new Date().getFullYear()), income: "", tax_deducted: "0", note: "" });
  const [problems, setProblems] = useState<string[]>([]);

  async function save() {
    const result = await send<PreviousIncome>("post", API.payroll.setup.previousIncome, { ...form, financial_year_start: Number(form.financial_year_start) });
    if (!result.ok) { setProblems(result.problems.length ? result.problems : [result.message]); return; }
    setProblems([]);
    setForm({ ...form, income: "", tax_deducted: "0", note: "" });
    refetch();
  }

  return (
    <div>
      {canEdit && (
        <div className={styles.toolbar}>
          <div style={{ width: 280 }}><SearchableSelect value={form.employee} onChange={employee => setForm({ ...form, employee })} options={employees} inputClassName="finput" placeholder={t("Select an employee")} /></div>
          <input className="finput" style={{ width: 120, height: 38 }} inputMode="numeric" value={form.financial_year_start} aria-label={t("Financial year starting")} onChange={event => setForm({ ...form, financial_year_start: event.target.value })} />
          <input className="finput" style={{ width: 160, height: 38 }} inputMode="decimal" value={form.income} placeholder={t("Income so far")} aria-label={t("Previous employer income")} onChange={event => setForm({ ...form, income: event.target.value })} />
          <input className="finput" style={{ width: 160, height: 38 }} inputMode="decimal" value={form.tax_deducted} placeholder={t("Tax deducted")} aria-label={t("Previous employer tax deducted")} onChange={event => setForm({ ...form, tax_deducted: event.target.value })} />
          <input className="finput" style={{ width: 200, height: 38 }} value={form.note} placeholder={t("Note (optional)")} aria-label={t("Note")} onChange={event => setForm({ ...form, note: event.target.value })} />
          <button className="btn btn-filled" type="button" onClick={save} disabled={isSending || !form.employee || !form.income}>{t("Save previous employer income")}</button>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? <div className={styles.empty}>{t("No previous employer income recorded.")}</div> : (
          <table className={styles.table}>
            <thead><tr><th>{t("Employee")}</th><th>{t("Financial year")}</th><th>{t("Income")}</th><th>{t("Tax deducted")}</th><th>{t("Note")}</th></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.id}><td>{row.employee_name} <span className={styles.muted}>{row.employee_code}</span></td><td>{row.financial_year_start}</td><td>{row.income}</td><td>{row.tax_deducted}</td><td>{row.note}</td></tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
