"use client";

// HR actions on an approved separation: withdraw it, change the last working
// day, or separate the employee now (backlog). The backend decides who may do
// each (SeparationRequest.lifecycle_actions) and re-checks on submit.

import { useRef, useState } from "react";
import { fmtDate } from "../_workflow";

export type LifecycleAction = "withdraw" | "change_date" | "process";

interface Props {
  action:        LifecycleAction;
  employeeName:  string;
  lastWorkingDay: string; // ISO date
  saving:        boolean;
  onClose:       () => void;
  onConfirm:     (values: { reason: string; newDate: string }) => void;
}

const TITLES: Record<LifecycleAction, string> = {
  withdraw:    "Withdraw Separation",
  change_date: "Change Last Working Day",
  process:     "Separate Employee",
};

export default function LifecycleModal({ action, employeeName, lastWorkingDay, saving, onClose, onConfirm }: Props) {
  const [reason,    setReason]    = useState("");
  const [newDate,   setNewDate]   = useState(lastWorkingDay);
  const [confirmed, setConfirmed] = useState(false);
  // Close only when the click both started and ended on the backdrop.
  const mouseDownOnOverlay = useRef(false);

  const ready =
    action === "process"     ? confirmed :
    action === "change_date" ? !!reason.trim() && !!newDate && newDate !== lastWorkingDay :
                               !!reason.trim();

  return (
    <div
      className="modal-overlay open"
      onMouseDown={e => { mouseDownOnOverlay.current = e.target === e.currentTarget; }}
      onClick={e => { if (mouseDownOnOverlay.current && e.target === e.currentTarget) onClose(); }}
    >
      <div className="modal" style={{ width: "min(480px, 95vw)" }}>
        <div className="modal-header">
          <div className="modal-title">{TITLES[action]} — {employeeName}</div>
          <button className="modal-close" onClick={onClose} suppressHydrationWarning>
            <i className="ti ti-x" />
          </button>
        </div>

        <div className="modal-body">
          {action === "withdraw" && (
            <div className="alert alert-warn mb-16">
              <i className="ti ti-alert-triangle" />
              <div>The separation is cancelled and the employee stays employed. The employee and the approvers are notified.</div>
            </div>
          )}

          {action === "process" && (
            <>
              <div className="alert alert-warn mb-16">
                <i className="ti ti-alert-triangle" />
                <div>
                  The last working day was {fmtDate(lastWorkingDay)}. The employee&apos;s account is deactivated and they are
                  signed out everywhere. Leave and work-from-home requests for dates after the last working day are cancelled,
                  and their pending approvals are reassigned. Face ID data is kept. This cannot be undone.
                </div>
              </div>
              <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 13 }}>
                <input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
                <span>I have reviewed this employee and want to separate them now.</span>
              </label>
            </>
          )}

          {action === "change_date" && (
            <div className="field-group">
              <label className="field-label">
                New Last Working Day <span style={{ color: "var(--error)" }}>*</span>
              </label>
              <input type="date" className="field-input" value={newDate} onChange={e => setNewDate(e.target.value)} />
              <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>Current: {fmtDate(lastWorkingDay)}</div>
            </div>
          )}

          {action !== "process" && (
            <div className="field-group">
              <label className="field-label">Reason <span style={{ color: "var(--error)" }}>*</span></label>
              <textarea
                className="field-input" rows={3} style={{ resize: "vertical" }}
                placeholder="Reason (required, kept in the audit trail)"
                value={reason} onChange={e => setReason(e.target.value)}
              />
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose} disabled={saving} suppressHydrationWarning>Cancel</button>
          <button
            className={`btn ${action === "change_date" ? "btn-filled" : "btn-danger"}`}
            disabled={saving || !ready}
            onClick={() => onConfirm({ reason: reason.trim(), newDate })}
            suppressHydrationWarning
          >
            {saving ? <><i className="ti ti-loader-2 spin" /> Saving…</> : TITLES[action]}
          </button>
        </div>
      </div>
    </div>
  );
}
