"use client";

// Additional salary: one-off amounts (bonus, arrear, recovery ...) for one employee on one payroll date. A draft is ignored;
// once submitted it is pulled into the slip whose period contains the date, added to the component or replacing it.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import DateInput from "@/components/shared/DateInput";
import SearchableSelect from "@/components/SearchableSelect";
import { useEmployeeOptions, useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { AdditionalSalaryItem, SalaryComponent } from "@/types/payrollSetup";
import styles from "./setup.module.css";

const EMPTY = { employee: "", component: "", amount: "", payroll_date: "", overwrite_existing: false, reason: "" };

interface AdditionalSalaryTabProps { canEdit: boolean }

export default function AdditionalSalaryTab({ canEdit }: AdditionalSalaryTabProps) {
  const t = useT();
  const employees = useEmployeeOptions();
  const { rows: components } = useSetupList<SalaryComponent>(API.payroll.setup.components, { active: "true" });
  const { rows, loading, refetch } = useSetupList<AdditionalSalaryItem>(API.payroll.setup.additionalSalary);
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState(EMPTY);
  const [message, setMessage] = useState("");

  async function create() {
    const result = await send<AdditionalSalaryItem>("post", API.payroll.setup.additionalSalary, form);
    setMessage(result.ok ? "" : result.message);
    if (result.ok) { setForm(EMPTY); refetch(); }
  }

  async function act(url: string) {
    const result = await send<AdditionalSalaryItem>("post", url);
    setMessage(result.ok ? "" : result.message);
    if (result.ok) refetch();
  }

  return (
    <div>
      {canEdit && (
        <div className="rrow" style={{ marginBottom: 12 }}>
          <div className="g3">
            <div className="f"><label>{t("Employee")}</label><SearchableSelect value={form.employee} onChange={employee => setForm({ ...form, employee })} options={employees} inputClassName="finput" placeholder={t("Select an employee")} /></div>
            <div className="f"><label htmlFor="add-component">{t("Component")}</label>
              <select id="add-component" className="finput" value={form.component} onChange={event => setForm({ ...form, component: event.target.value })}>
                <option value="">{t("Select a component")}</option>
                {components.map(component => <option key={component.id} value={component.abbreviation}>{component.abbreviation} · {component.name}</option>)}
              </select></div>
            <div className="f"><label htmlFor="add-amount">{t("Amount")}</label><input id="add-amount" className="finput" inputMode="decimal" value={form.amount} onChange={event => setForm({ ...form, amount: event.target.value })} /></div>
            <div className="f"><label htmlFor="add-date">{t("Payroll date")}</label><DateInput id="add-date" className="finput" value={form.payroll_date} onChange={iso => setForm({ ...form, payroll_date: iso })} /></div>
            <div className="f"><label htmlFor="add-reason">{t("Reason")}</label><input id="add-reason" className="finput" value={form.reason} onChange={event => setForm({ ...form, reason: event.target.value })} /></div>
          </div>
          <div className="flex items-center justify-between" style={{ gap: 10, flexWrap: "wrap" }}>
            <label className="chkline"><input type="checkbox" checked={form.overwrite_existing} onChange={event => setForm({ ...form, overwrite_existing: event.target.checked })} />{t("Replace the calculated amount instead of adding to it")}</label>
            <button className="btn btn-filled" type="button" onClick={create} disabled={isSending || !form.employee || !form.component || !form.amount || !form.payroll_date}>{t("Save as draft")}</button>
          </div>
          {message && <span className="hint bad">{message}</span>}
        </div>
      )}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? <div className={styles.empty}>{t("No additional salary yet.")}</div> : (
          <table className={styles.table}>
            <thead><tr><th>{t("Employee")}</th><th>{t("Component")}</th><th>{t("Amount")}</th><th>{t("Payroll date")}</th><th>{t("How")}</th><th>{t("Status")}</th><th /></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id}>
                  <td>{row.employee_name} <span className={styles.muted}>{row.employee_code}</span></td>
                  <td className={styles.mono}>{row.component}</td>
                  <td>{row.amount}</td>
                  <td>{formatDate(row.payroll_date)}</td>
                  <td>{row.overwrite_existing ? t("Replaces") : t("Adds")}</td>
                  <td><span className={`chip ${row.status === "submitted" ? "ok" : row.status === "draft" ? "warn" : ""}`}>{t(row.status_label)}</span></td>
                  <td>
                    {canEdit && row.status === "draft" && <button className="btn btn-ghost btn-sm" type="button" onClick={() => act(API.payroll.setup.additionalSubmit(row.id))}>{t("Submit")}</button>}
                    {canEdit && row.status === "submitted" && <button className="btn btn-ghost btn-sm" type="button" onClick={() => act(API.payroll.setup.additionalCancel(row.id))}>{t("Cancel")}</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
