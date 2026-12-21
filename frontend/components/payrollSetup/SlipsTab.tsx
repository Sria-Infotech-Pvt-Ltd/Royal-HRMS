"use client";

// New-engine salary slips (shadow): calculate a draft slip for one employee and month, see every slip made, open one.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import SearchableSelect from "@/components/SearchableSelect";
import { useEmployeeOptions, useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { SalarySlip } from "@/types/payrollSetup";
import SlipView from "./SlipView";
import styles from "./setup.module.css";

const STATUS_TONE: Record<SalarySlip["status"], string> = { draft: "warn", submitted: "ok", cancelled: "", withheld: "crit" };

function monthBounds(month: string): { start: string; end: string } {
  const [year, monthIndex] = month.split("-").map(Number);
  const last = new Date(year, monthIndex, 0).getDate();
  return { start: `${month}-01`, end: `${month}-${String(last).padStart(2, "0")}` };
}

interface SlipsTabProps { canEdit: boolean }

export default function SlipsTab({ canEdit }: SlipsTabProps) {
  const t = useT();
  const employees = useEmployeeOptions();
  const { rows, loading, refetch } = useSetupList<SalarySlip>(API.payroll.setup.slips);
  const { send, isSending } = useSetupSend();
  const [employee, setEmployee] = useState("");
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7));
  const [opened, setOpened] = useState<SalarySlip | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  async function calculate() {
    const { start, end } = monthBounds(month);
    const result = await send<SalarySlip>("post", API.payroll.setup.slips, { employee, period_start: start, period_end: end });
    if (!result.ok || !result.data) { setProblems(result.problems.length ? result.problems : [result.message]); return; }
    setProblems([]);
    refetch();
    setOpened(result.data);
  }

  return (
    <div>
      {canEdit && (
        <div className={styles.toolbar}>
          <div style={{ width: 320 }}><SearchableSelect value={employee} onChange={setEmployee} options={employees} inputClassName="finput" placeholder={t("Select an employee")} /></div>
          <input type="month" className="finput" style={{ width: 170, height: 38 }} value={month} onChange={event => setMonth(event.target.value)} aria-label={t("Month")} />
          <button className="btn btn-filled" type="button" onClick={calculate} disabled={isSending || !employee || !month}>
            <i className="ti ti-calculator" /> {isSending ? t("Calculating…") : t("Calculate slip")}
          </button>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{t("No salary slips from the new engine yet.")}</div>
        ) : (
          <table className={styles.table}>
            <thead><tr><th>{t("Employee")}</th><th>{t("Period")}</th><th>{t("Payment days")}</th><th>{t("Gross pay")}</th><th>{t("Deductions")}</th><th>{t("Net pay")}</th><th>{t("Status")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setOpened(row)}>
                  <td>{row.employee_name} <span className={styles.muted}>{row.employee_code}</span></td>
                  <td>{formatDate(row.period_start)} → {formatDate(row.period_end)}</td>
                  <td>{row.payment_days} / {row.total_working_days}</td>
                  <td>{row.gross_pay}</td>
                  <td>{row.total_deduction}</td>
                  <td><b>{row.rounded_total}</b></td>
                  <td><span className={`chip ${STATUS_TONE[row.status]}`}>{t(row.status_label)}</span>{row.is_shadow && <span className="chip info" style={{ marginLeft: 4 }}>{t("Shadow")}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {opened && <SlipView key={opened.id} slip={opened} canEdit={canEdit} onClose={() => setOpened(null)} onChanged={slip => { setOpened(slip); refetch(); }} />}
    </div>
  );
}
