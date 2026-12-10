"use client";

// The employee's side of a dispatched payslip: confirm it ("Looks correct") or raise a query to HR while the query window is
// open, then see the query and HR's answer. The server enforces the window and who may do what; this only shows what applies.

import { useState } from "react";
import { formatDateTime } from "@/lib/formatDate";
import { tr } from "@/lib/i18n/tr";
import { MAX_QUERY_TEXT, useMyPayslipQueries, usePayslipActions } from "@/hooks/usePayslipQueries";
import type { ApiPayslip } from "./types";

interface Props {
  slip: ApiPayslip;
  /** Runs after the employee confirmed the payslip or raised a query, so the page can reload the payslip's status. */
  onChanged: () => void;
}

export default function PayslipQueryPanel({ slip, onChanged }: Props) {
  const queries = useMyPayslipQueries(slip.id);
  const [isWriting, setIsWriting] = useState(false);
  const [text, setText] = useState("");
  // Read once when the panel opens, not on every render: the window closing while the page is open is caught by the server.
  const [openedAt] = useState(() => Date.now());
  const { acknowledge, raiseQuery, isSaving, actionError } = usePayslipActions(slip.id, () => {
    queries.refetch();
    onChanged();
  });

  const deadline = slip.query_deadline ? formatDateTime(slip.query_deadline) : null;
  const isWindowOpen = !slip.query_deadline || new Date(slip.query_deadline).getTime() > openedAt;
  const canQuery = isWindowOpen && (slip.status === "sent" || slip.status === "acknowledged");
  const ownQueries = queries.data?.results ?? [];
  if (!canQuery && ownQueries.length === 0) return null;

  async function send() {
    if (await raiseQuery(text)) {
      setText("");
      setIsWriting(false);
    }
  }

  return (
    <div className="ess-card">
      <h2>{tr("Questions about this payslip?")}</h2>
      {canQuery && deadline && (
        <p>
          {slip.status === "acknowledged"
            ? tr("You confirmed this payslip. You can still raise a query by {date}.", { date: deadline })
            : tr("Check your payslip. If anything looks wrong, raise a query by {date}.", { date: deadline })}
        </p>
      )}
      {slip.status === "queried" && <p>{tr("Your query was sent to HR. You will be notified when they answer.")}</p>}
      {actionError && <div className="alert alert-error" role="alert" style={{ marginBottom: 10 }}>{actionError}</div>}

      {isWriting ? (
        <div className="field-group">
          <textarea
            className="field-input"
            rows={4}
            maxLength={MAX_QUERY_TEXT}
            aria-label={tr("Raise a query")}
            placeholder={tr("Describe what looks wrong, for example a missing allowance or the wrong number of leave days.")}
            value={text}
            onChange={event => setText(event.target.value)}
          />
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <button className="rvbtn pri" type="button" disabled={isSaving || !text.trim()} onClick={send}>
              {isSaving ? tr("Sending…") : tr("Send")}
            </button>
            <button className="rvbtn ghost" type="button" disabled={isSaving} onClick={() => { setIsWriting(false); setText(""); }}>
              {tr("Cancel")}
            </button>
          </div>
        </div>
      ) : canQuery && (
        <div style={{ display: "flex", gap: 8 }}>
          {slip.status === "sent" && (
            <button className="rvbtn ghost" type="button" disabled={isSaving} onClick={acknowledge}>{tr("Looks correct")}</button>
          )}
          <button className="rvbtn pri" type="button" disabled={isSaving} onClick={() => setIsWriting(true)}>{tr("Raise a query")}</button>
        </div>
      )}

      {ownQueries.map(query => (
        <div key={query.id} style={{ borderTop: "1px solid var(--line)", marginTop: 12, paddingTop: 10, fontSize: 12 }}>
          <b>{tr("Your query")}</b> <small style={{ color: "var(--muted)" }}>{formatDateTime(query.created_at)}</small>
          <p style={{ whiteSpace: "pre-wrap", margin: "4px 0 0" }}>{query.description}</p>
          {query.status === "resolved" && (
            <div style={{ marginTop: 8 }}>
              <b>{tr("HR's answer")}</b>
              <p style={{ whiteSpace: "pre-wrap", margin: "4px 0" }}>{query.resolution_note}</p>
              <small style={{ color: "var(--muted)" }}>
                {tr("Answered by {name} on {date}", { name: query.resolved_by_name ?? "", date: formatDateTime(query.updated_at) })}
              </small>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
