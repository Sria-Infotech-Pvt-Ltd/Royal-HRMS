"use client";

// Journals of one submitted entry: what is missing before posting, post the accrual and the payment entry (payroll.approve), reverse with a
// reason, export CSV or JSON, and see the reconciliation. Journals are records to export; nothing posts to a real ledger.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import { useFetch } from "@/hooks/useFetch";
import { useSetupDownload, useSetupSend } from "@/hooks/usePayrollSetup";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { AccountingStatus, Journal } from "@/types/payrollAccounting";
import ReconciliationView from "./ReconciliationView";
import SubmittedEntryPicker from "./SubmittedEntryPicker";
import styles from "./setup.module.css";

export default function JournalsPanel() {
  const t = useT();
  const canApprove = usePermission("payroll.approve");
  const [entryId, setEntryId] = useState("");
  const { data, refetch } = useFetch<AccountingStatus>(entryId ? API.payroll.setup.entryAccounting(entryId) : null);
  const { send, isSending } = useSetupSend();
  const { download } = useSetupDownload();
  const [reversing, setReversing] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [message, setMessage] = useState("");

  async function act(url: string, body?: object) {
    const result = await send<Journal>("post", url, body);
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
    if (result.ok) { setReversing(null); setReason(""); }
    refetch();
  }
  const hasPosted = (kind: Journal["kind"]) => (data?.journals ?? []).some(journal => journal.kind === kind && journal.status === "posted");

  return (
    <div>
      <div className={styles.toolbar}>
        <SubmittedEntryPicker value={entryId} onChange={setEntryId} />
        {canApprove && entryId && !hasPosted("accrual") && <button className="btn btn-filled" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.entryAccrual(entryId))}>{t("Post accrual")}</button>}
        {canApprove && entryId && hasPosted("accrual") && !hasPosted("payment") && <button className="btn btn-filled" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.entryPayment(entryId))}>{t("Post payment entry")}</button>}
      </div>
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><b>{t("This cannot be posted yet")}</b><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      {message && <p className="hint" role="status">{message}</p>}
      {!entryId && <div className={styles.empty}>{t("Choose a submitted payroll entry.")}</div>}
      {data && data.missing.length > 0 && <div className="note info"><b>{t("Before posting")}</b><ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{data.missing.map(item => <li key={item}>{item}</li>)}</ul></div>}
      {data?.journals.map(journal => (
        <section key={journal.id} aria-label={journal.reference} style={{ marginTop: 14 }}>
          <h3>{journal.reference} <span className={`chip ${journal.status === "posted" ? "ok" : ""}`}>{journal.kind_display} · {t(journal.status === "posted" ? "Posted" : "Reversed")}</span></h3>
          <div className={styles.muted}>{formatDate(journal.posting_date)} · Dr {journal.total_debit} = Cr {journal.total_credit}{journal.reason ? ` · ${journal.reason}` : ""}</div>
          <table className={styles.table}>
            <thead><tr><th>{t("Account")}</th><th>{t("Cost centre")}</th><th>{t("Debit")}</th><th>{t("Credit")}</th><th>{t("Narration")}</th></tr></thead>
            <tbody>{journal.lines.map((line, index) => <tr key={index}><td className={styles.mono}>{line.account_code}</td><td>{line.cost_centre}</td><td>{line.debit}</td><td>{line.credit}</td><td>{line.narration}</td></tr>)}</tbody>
          </table>
          <div className={styles.toolbar} style={{ marginTop: 8 }}>
            <button className="btn btn-ghost btn-sm" type="button" onClick={async () => setMessage(await download(API.payroll.setup.journalExport(journal.id), `${journal.reference}.csv`, { as: "csv" }))}>{t("Export CSV")}</button>
            <button className="btn btn-ghost btn-sm" type="button" onClick={async () => setMessage(await download(API.payroll.setup.journalExport(journal.id), `${journal.reference}.json`, { as: "json" }))}>{t("Export JSON")}</button>
            {canApprove && journal.status === "posted" && (journal.kind === "accrual" || journal.kind === "payment") && reversing !== journal.id && (
              <button className="btn btn-ghost btn-sm" type="button" onClick={() => { setReversing(journal.id); setReason(""); setProblems([]); }}>{t("Reverse")}</button>
            )}
          </div>
          {reversing === journal.id && (
            <div className={styles.toolbar}>
              <input className="finput" style={{ width: 300, height: 38 }} value={reason} onChange={event => setReason(event.target.value)} placeholder={t("Reason for the reversal")} aria-label={t("Reason for the reversal")} maxLength={300} />
              <button className="btn btn-filled" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.journalReverse(journal.id), { reason })}>{t("Confirm reversal")}</button>
              <button className="btn" type="button" onClick={() => setReversing(null)}>{t("Keep journal")}</button>
            </div>
          )}
        </section>
      ))}
      {data && <ReconciliationView report={data.reconciliation} />}
    </div>
  );
}
