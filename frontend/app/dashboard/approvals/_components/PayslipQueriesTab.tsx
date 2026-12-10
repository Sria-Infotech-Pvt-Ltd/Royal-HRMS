"use client";

// Approvals > Payslip Queries: the questions employees raised about their dispatched payslips, for branch HR / branch admins
// (payroll.query_respond, their own branch) and payroll admins. Answering one notifies the employee and marks the payslip
// resolved, which the salary transfer waits for. The server decides whose queries are listed and who may answer.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { formatDate, formatDateTime } from "@/lib/formatDate";
import { MAX_QUERY_TEXT, useAnswerPayslipQuery, usePayslipQueryQueue, type PayslipQueryFilter } from "@/hooks/usePayslipQueries";
import type { PayslipQuery } from "@/types/payroll";

const PAGE_SIZE = 20; // the server's default page size (core/pagination.py)
const FILTERS: { key: PayslipQueryFilter; label: string }[] = [
  { key: "open", label: "Open" }, { key: "resolved", label: "Resolved" }, { key: "all", label: "All" },
];

const inr = (amount: string) => `₹${Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;

function QueryRow({ query, onAnswered }: { query: PayslipQuery; onAnswered: () => void }) {
  const t = useT();
  const [isAnswering, setIsAnswering] = useState(false);
  const [note, setNote] = useState("");
  const { answer, isSaving, actionError } = useAnswerPayslipQuery(onAnswered);

  return (
    <tr>
      <td>
        <div style={{ fontWeight: 600, fontSize: 13 }}>{query.raised_by_name}</div>
        <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{[query.employee_id_code, query.branch_name].filter(Boolean).join(" · ")}</div>
      </td>
      <td style={{ fontSize: 12 }}>{formatDate(query.cycle_start)} – {formatDate(query.cycle_end)}</td>
      <td style={{ textAlign: "right", fontWeight: 600 }}>{inr(query.net_pay)}</td>
      <td style={{ maxWidth: 420 }}>
        <div style={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{query.description}</div>
        <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>{formatDateTime(query.created_at)}</div>
        {query.status === "resolved" && (
          <div style={{ marginTop: 8, padding: 8, borderRadius: 8, background: "var(--bg-low)", fontSize: 12 }}>
            <div style={{ whiteSpace: "pre-wrap" }}>{query.resolution_note}</div>
            <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>
              {t("Answered by {name} on {date}", { name: query.resolved_by_name ?? "", date: formatDateTime(query.updated_at) })}
            </div>
          </div>
        )}
        {isAnswering && (
          <div style={{ marginTop: 8 }}>
            {actionError && <div className="alert alert-error" role="alert" style={{ marginBottom: 6 }}>{actionError}</div>}
            <textarea
              className="field-input"
              rows={3}
              maxLength={MAX_QUERY_TEXT}
              aria-label={t("Answer")}
              placeholder={t("Write your answer to the employee.")}
              value={note}
              onChange={event => setNote(event.target.value)}
            />
            <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
              <button className="btn btn-filled btn-sm" type="button" disabled={isSaving || !note.trim()} onClick={() => answer(query.id, note)}>
                {isSaving ? t("Sending…") : t("Send")}
              </button>
              <button className="btn btn-ghost btn-sm" type="button" disabled={isSaving} onClick={() => { setIsAnswering(false); setNote(""); }}>
                {t("Cancel")}
              </button>
            </div>
          </div>
        )}
      </td>
      <td>
        {query.status === "open"
          ? <span className="badge badge-warn">{t("Open")}</span>
          : <span className="badge badge-success">{t("Resolved")}</span>}
      </td>
      <td>
        {query.status === "open" && !isAnswering && (
          <button className="btn btn-outline btn-sm" type="button" onClick={() => setIsAnswering(true)}>
            <i className="ti ti-message-reply" /> {t("Answer")}
          </button>
        )}
      </td>
    </tr>
  );
}

export default function PayslipQueriesTab() {
  const t = useT();
  const [filter, setFilter] = useState<PayslipQueryFilter>("open");
  const [page, setPage] = useState(1);
  const { data, loading, error, refetch } = usePayslipQueryQueue(filter, page);
  const queries = data?.results ?? [];
  const totalPages = Math.max(1, Math.ceil((data?.count ?? 0) / PAGE_SIZE));

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title"><i className="ti ti-message-question" /> {t("Payslip Queries")}</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            {t("Questions employees raised about their payslips. Answer each one; the employee is notified.")}
          </div>
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          {FILTERS.map(option => (
            <button
              key={option.key}
              type="button"
              className={`btn btn-sm ${filter === option.key ? "btn-filled" : "btn-ghost"}`}
              onClick={() => { setFilter(option.key); setPage(1); }}
            >
              {t(option.label)}
            </button>
          ))}
          <button className="btn btn-ghost btn-sm" type="button" onClick={refetch} aria-label={t("Refresh")}><i className="ti ti-refresh" /></button>
        </div>
      </div>

      {error && <div className="alert alert-error" style={{ margin: 0, borderRadius: 0 }}>{error}</div>}
      {loading ? (
        <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)" }}><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} /></div>
      ) : queries.length === 0 ? (
        <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>{t("No payslip queries to show.")}</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("Employee")}</th>
                <th>{t("Period")}</th>
                <th style={{ textAlign: "right" }}>{t("Net pay")}</th>
                <th>{t("Description")}</th>
                <th>{t("Status")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {queries.map(query => <QueryRow key={query.id} query={query} onAnswered={refetch} />)}
            </tbody>
          </table>
        </div>
      )}

      {totalPages > 1 && (
        <div style={{ padding: "12px 20px", display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 10, fontSize: 12 }}>
          <button className="btn btn-ghost btn-sm" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("Previous")}</button>
          <span>{t("Page {page} of {total}", { page, total: totalPages })}</span>
          <button className="btn btn-ghost btn-sm" type="button" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>{t("Next")}</button>
        </div>
      )}
    </div>
  );
}
