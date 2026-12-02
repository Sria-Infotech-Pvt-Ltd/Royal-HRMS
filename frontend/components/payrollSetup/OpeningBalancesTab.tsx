"use client";

// Opening balances for a mid-year go-live: what each employee had earned, paid in tax and claimed before the new engine took over.
// Import a CSV or pull the figures from live payroll, read the validation report (employee codes and problems only), then a DIFFERENT
// person with payroll.approve approves the batch. Only an approved batch is used by the tax projection.

import { useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { rowsOf } from "@/lib/listResponse";
import { API } from "@/lib/api/endpoints";
import type { OpeningBatch, OpeningRow, Paged } from "@/types/payrollSetup";
import styles from "./setup.module.css";

const TONE: Record<OpeningBatch["status"], string> = { draft: "warn", approved: "ok", cancelled: "" };

interface OpeningBalancesTabProps { canEdit: boolean }

function BatchDetail({ batch, onChanged }: { batch: OpeningBatch; onChanged: () => void }) {
  const t = useT();
  const canApprove = usePermission("payroll.approve");
  const canEdit = usePermission("payroll.edit");
  const rows = useFetch<Paged<OpeningRow>>(`${API.payroll.setup.openingRows(batch.id)}?page_size=100`);
  const { send, isSending } = useSetupSend();
  const [reason, setReason] = useState("");
  const [isCancelling, setIsCancelling] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const { errors, warnings } = batch.validation;
  const canCancel = batch.status === "draft" ? canEdit : batch.status === "approved" ? canApprove : false;

  async function act(url: string, body?: object) {
    const result = await send<OpeningBatch>("post", url, body);
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
    if (result.ok) { setIsCancelling(false); setReason(""); }
    onChanged();
  }

  return (
    <div style={{ marginTop: 16 }}>
      <h3>FY {batch.financial_year_start} · {batch.cutover_month} <span className={`chip ${TONE[batch.status]}`}>{t(batch.status_display)}</span></h3>
      <div className={styles.muted}>{t("Prepared by")} {batch.prepared_by_name} · {batch.row_count} {t("employees")}</div>
      {errors.length > 0 && (
        <div className={styles.problems} role="alert" style={{ margin: "10px 0" }}>
          <b>{t("Problems to fix (approval is blocked)")}</b>
          <ul>{errors.map((item, index) => <li key={index}>{item.employee_code}: {item.problem}</li>)}</ul>
        </div>
      )}
      {warnings.length > 0 && (
        <div className="note info" style={{ margin: "10px 0" }}>
          <b>{t("Warnings")}</b>
          <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{warnings.map((item, index) => <li key={index}>{item.employee_code}: {item.problem}</li>)}</ul>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert"><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.toolbar}>
        {canApprove && batch.status === "draft" && <button className="btn btn-filled" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.openingApprove(batch.id))}><i className="ti ti-check" /> {t("Approve opening balances")}</button>}
        {canCancel && !isCancelling && <button className="btn" type="button" onClick={() => setIsCancelling(true)}>{t("Cancel batch")}</button>}
      </div>
      {isCancelling && (
        <div className={styles.toolbar}>
          <input className="finput" style={{ width: 320, height: 38 }} value={reason} onChange={event => setReason(event.target.value)} placeholder={t("Reason for cancelling")} aria-label={t("Reason for cancelling")} maxLength={300} />
          <button className="btn btn-filled" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.openingCancel(batch.id), { reason })}>{t("Confirm cancel")}</button>
          <button className="btn" type="button" onClick={() => { setIsCancelling(false); setReason(""); }}>{t("Keep batch")}</button>
        </div>
      )}
      {batch.cancel_reason && <div className={styles.muted}>{t("Cancelled because")}: {batch.cancel_reason}</div>}
      <div className={styles.wrap}>
        <table className={styles.table}>
          <thead><tr><th>{t("Employee code")}</th><th>{t("Taxable earnings")}</th><th>{t("Tax deducted")}</th><th>{t("Exemptions")}</th><th>{t("Previous employer income")}</th><th>{t("Previous employer tax")}</th></tr></thead>
          <tbody>{rowsOf<OpeningRow>(rows.data).map(row => (
            <tr key={row.id}><td className={styles.mono}>{row.employee_code}</td><td>{row.taxable_earnings}</td><td>{row.tds_deducted}</td><td>{row.exemptions}</td><td>{row.previous_employer_income}</td><td>{row.previous_employer_tax}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}

export default function OpeningBalancesTab({ canEdit }: OpeningBalancesTabProps) {
  const t = useT();
  const { rows, loading, refetch } = useSetupList<OpeningBatch>(API.payroll.setup.openingBalances);
  const { send, isSending } = useSetupSend();
  const file = useRef<HTMLInputElement>(null);
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [month, setMonth] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const current = rows.find(row => row.id === selected) ?? null;

  async function prepare(source: "csv" | "live") {
    const form = new FormData();
    form.append("financial_year_start", year);
    form.append("cutover_month", month);
    form.append("source", source);
    const chosen = file.current?.files?.[0];
    if (source === "csv" && chosen) form.append("file", chosen);
    const result = await send<OpeningBatch>("post", API.payroll.setup.openingBalances, form);
    if (!result.ok || !result.data) { setProblems(result.problems.length ? result.problems : [result.message]); return; }
    setProblems([]);
    if (file.current) file.current.value = "";
    refetch();
    setSelected(result.data.id);
  }

  return (
    <div>
      <div className="note info"><b>{t("Go-live balances")}</b>{t("Figures from before the new engine took over. Used by the income tax projection once a different person approves them.")}</div>
      {canEdit && (
        <div className={styles.toolbar} style={{ marginTop: 12 }}>
          <input className="finput" style={{ width: 110, height: 38 }} inputMode="numeric" value={year} aria-label={t("Financial year starting")} onChange={event => setYear(event.target.value)} />
          <input type="month" className="finput" style={{ width: 170, height: 38 }} value={month} aria-label={t("First month calculated by the new engine")} onChange={event => setMonth(event.target.value)} />
          <input ref={file} type="file" accept=".csv,text/csv" aria-label={t("Opening balances CSV file")} />
          <button className="btn btn-filled" type="button" disabled={isSending || !month} onClick={() => prepare("csv")}>{t("Import CSV")}</button>
          <button className="btn" type="button" disabled={isSending || !month} onClick={() => prepare("live")}>{t("Pull from live payroll")}</button>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? <div className={styles.empty}>{t("No opening balances imported yet.")}</div> : (
          <table className={styles.table}>
            <thead><tr><th>{t("Financial year")}</th><th>{t("First month calculated")}</th><th>{t("Source")}</th><th>{t("Employees")}</th><th>{t("Problems")}</th><th>{t("Status")}</th></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.id} className={styles.clickable} onClick={() => setSelected(row.id)}>
                <td>{row.financial_year_start}</td><td>{row.cutover_month}</td><td>{row.source === "csv" ? t("CSV file") : t("Live payroll")}</td><td>{row.row_count}</td>
                <td>{row.validation.errors.length} / {row.validation.warnings.length}</td>
                <td><span className={`chip ${TONE[row.status]}`}>{t(row.status_display)}</span></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {current && <BatchDetail key={`${current.id}-${current.status}`} batch={current} onChanged={refetch} />}
    </div>
  );
}
