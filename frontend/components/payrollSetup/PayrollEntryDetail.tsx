"use client";

// One payroll entry: progress bar, summary (only for people with payroll.view: the server leaves it out otherwise), the actions
// that apply to its status, and the list of employees that failed (code and reason only).

import { useState } from "react";
import { usePayrollEntry, usePayrollEntryActions } from "@/hooks/usePayrollEntry";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import type { PayrollEntry } from "@/types/payrollSetup";
import styles from "./setup.module.css";

const TONE: Record<PayrollEntry["status"], string> = { draft: "warn", creating: "info", slips_created: "warn", submitted: "ok", cancelled: "" };

interface PayrollEntryDetailProps { entryId: string; canEdit: boolean; onChanged: () => void }

export default function PayrollEntryDetail({ entryId, canEdit, onChanged }: PayrollEntryDetailProps) {
  const t = useT();
  const canApprove = usePermission("payroll.approve");
  const { entry, failedRows, reload } = usePayrollEntry(entryId);
  const actions = usePayrollEntryActions();
  const [problems, setProblems] = useState<string[]>([]);
  if (!entry) return <div className={styles.empty}>{t("Loading…")}</div>;

  async function act(call: () => Promise<{ ok: boolean; message: string; problems: string[] }>) {
    const result = await call();
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
    reload();
    onChanged();
  }
  const percent = entry.total_employees ? Math.round((entry.processed_count / entry.total_employees) * 100) : 0;
  const isOpen = entry.status !== "cancelled" && entry.status !== "submitted";
  const cancelNow = () => {
    const reason = window.prompt(t("Why is this entry being cancelled?"));
    if (reason) void act(() => actions.cancel(entry.id, reason));
  };

  return (
    <div style={{ marginTop: 16 }}>
      <h3>{entry.period_start} → {entry.period_end} <span className={`chip ${TONE[entry.status]}`}>{t(entry.status_display)}</span> <span className="chip info">{t("Shadow")}</span></h3>
      <div className={styles.muted}>{t("Prepared by")} {entry.prepared_by_name}</div>
      <div className={styles.progress} role="progressbar" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}><div className={styles.progressFill} style={{ width: `${percent}%` }} /></div>
      <div>{entry.processed_count} / {entry.total_employees} {t("employees done")} · {entry.created_count} {t("slips created")} · {entry.failed_count} {t("failed")}</div>
      {entry.summary && (
        <div className={styles.summaryGrid}>
          <div className={styles.summaryCell}>{t("Headcount")}<b>{entry.summary.headcount}</b></div>
          <div className={styles.summaryCell}>{t("Total gross")}<b>{entry.summary.total_gross}</b></div>
          <div className={styles.summaryCell}>{t("Total deductions")}<b>{entry.summary.total_deductions}</b></div>
          <div className={styles.summaryCell}>{t("Total net")}<b>{entry.summary.total_net}</b></div>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert"><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.toolbar}>
        {canEdit && (entry.status === "draft" || entry.status === "creating") && (
          <button className="btn btn-filled" type="button" disabled={actions.isSending} onClick={() => act(() => actions.run(entry.id, false))}>
            <i className="ti ti-player-play" /> {entry.status === "creating" ? t("Resume slip creation") : t("Create slips")}
          </button>
        )}
        {canEdit && entry.status === "slips_created" && entry.failed_count > 0 && (
          <button className="btn" type="button" disabled={actions.isSending} onClick={() => act(() => actions.run(entry.id, true))}>{t("Retry failed")}</button>
        )}
        {canApprove && entry.status === "slips_created" && (
          <button className="btn btn-filled" type="button" disabled={actions.isSending} onClick={() => act(() => actions.submit(entry.id, entry.failed_count > 0))}>
            <i className="ti ti-check" /> {t("Submit entry")}
          </button>
        )}
        {(canEdit || canApprove) && isOpen && <button className="btn" type="button" disabled={actions.isSending} onClick={cancelNow}>{t("Cancel entry")}</button>}
      </div>
      {entry.cancel_reason && <div className={styles.muted}>{t("Cancelled because")}: {entry.cancel_reason}</div>}
      {failedRows.length > 0 && (
        <table className={styles.table}>
          <thead><tr><th>{t("Employee code")}</th><th>{t("Reason")}</th></tr></thead>
          <tbody>{failedRows.map(row => <tr key={row.id}><td>{row.employee_code}</td><td>{row.error}</td></tr>)}</tbody>
        </table>
      )}
    </div>
  );
}
