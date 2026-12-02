"use client";

// A payroll approver changes an employee's tax regime AFTER the lock date. A reason is mandatory and the change is written to the audit log.

import { useState } from "react";
import SearchableSelect from "@/components/SearchableSelect";
import { useEmployeeOptions, useSetupSend } from "@/hooks/usePayrollSetup";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import styles from "./setup.module.css";

export default function RegimeOverridePanel() {
  const t = useT();
  const canApprove = usePermission("payroll.approve");
  const employees = useEmployeeOptions();
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState({ employee: "", financial_year_start: String(new Date().getFullYear()), tax_regime: "old", reason: "" });
  const [problems, setProblems] = useState<string[]>([]);
  const [done, setDone] = useState("");

  async function save() {
    const result = await send<{ employee_code: string; tax_regime: string }>("post", API.payroll.setup.regimeOverride, { ...form, financial_year_start: Number(form.financial_year_start) });
    setDone(result.ok && result.data ? `${result.data.employee_code}: ${result.data.tax_regime === "old" ? t("Old regime") : t("New regime")}` : "");
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
  }

  if (!canApprove) return <div className={styles.empty}>{t("Changing a locked tax regime needs the payroll approve permission.")}</div>;
  return (
    <div>
      <div className="note info"><b>{t("Override the regime lock")}</b>{t("Use only when the lock date has passed. The reason is recorded in the audit log.")}</div>
      <div className={styles.toolbar} style={{ marginTop: 12 }}>
        <div style={{ width: 280 }}><SearchableSelect value={form.employee} onChange={employee => setForm({ ...form, employee })} options={employees} inputClassName="finput" placeholder={t("Select an employee")} /></div>
        <input className="finput" style={{ width: 110, height: 38 }} inputMode="numeric" value={form.financial_year_start} aria-label={t("Financial year starting")} onChange={event => setForm({ ...form, financial_year_start: event.target.value })} />
        <select className="finput" style={{ width: 150, height: 38 }} value={form.tax_regime} aria-label={t("Regime")} onChange={event => setForm({ ...form, tax_regime: event.target.value })}>
          <option value="old">{t("Old regime")}</option>
          <option value="new">{t("New regime")}</option>
        </select>
        <input className="finput" style={{ width: 300, height: 38 }} value={form.reason} placeholder={t("Reason (required)")} aria-label={t("Reason for the override")} maxLength={300} onChange={event => setForm({ ...form, reason: event.target.value })} />
        <button className="btn btn-filled" type="button" disabled={isSending || !form.employee} onClick={save}>{t("Override regime")}</button>
      </div>
      {problems.length > 0 && <div className={styles.problems} role="alert"><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      {done && <p className="hint" role="status">{t("Regime changed")}: {done}</p>}
    </div>
  );
}
