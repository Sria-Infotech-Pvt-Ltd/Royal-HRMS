"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";

/** Payroll attendance gate for a cycle (attendance-summary → attendance_gate). */
export interface AttendanceGateInfo {
  employees: number;
  missing_days: number;
  incomplete_days: number;
  /** Correction requests / late-arrival justifications in the period still awaiting a decision. */
  pending_corrections?: number;
  pending?: { employee_uuid: string; employee_id: string; full_name: string; pending_count: number; dates: string[] }[];
  has_gaps: boolean;
  /** Final approval and payroll processing are refused until corrected or overridden. */
  blocked: boolean;
  can_override: boolean;
  /** Send Payroll Reminder allowed (payroll access to the branch, before processing). */
  can_send_reminder?: boolean;
  override: {
    by: string | null;
    at: string;
    reason: string;
    employees?: number;
    missing_days?: number;
    incomplete_days?: number;
    pending_corrections?: number;
  } | null;
  last_invalidated_at: string | null;
}

export const OVERRIDE_MIN_REASON = 10;

const fmtWhen = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** "1 employee: 2 working days without attendance, 0 incomplete" */
export function gapSummary(employees: number, missing: number, incomplete: number): string {
  return `${employees} employee${employees === 1 ? "" : "s"}: ${missing} working day${missing === 1 ? "" : "s"} without attendance, ${incomplete} incomplete`;
}

/** "3 attendance requests awaiting a decision" (empty when none). */
export function pendingSummary(count?: number | null): string {
  if (!count) return "";
  return `${count} attendance correction / late-arrival request${count === 1 ? "" : "s"} awaiting a decision`;
}

/** What blocks the cycle: attendance gaps, pending requests, or both. */
export function blockSummary(g: {
  employees?: number; missing_days?: number; incomplete_days?: number; pending_corrections?: number;
}): string {
  const parts: string[] = [];
  if (g.missing_days || g.incomplete_days) {
    parts.push(gapSummary(g.employees ?? 0, g.missing_days ?? 0, g.incomplete_days ?? 0));
  }
  const pending = pendingSummary(g.pending_corrections);
  if (pending) parts.push(pending);
  return parts.join("; ");
}

/** Blocked notice with the Override action, the active override's details, and a
 *  notice when approvals were reset because attendance changed after them. */
export default function AttendanceGatePanel({ cycleId, gate, cycleStatus, onChanged, showReminder = false }: {
  cycleId: string;
  gate?: AttendanceGateInfo | null;
  cycleStatus?: string;
  onChanged: () => void;
  /** Payroll run only: the Send Payroll Reminder button. */
  showReminder?: boolean;
}) {
  const [open, setOpen] = useState(false);
  if (!gate) return null;
  const reset = gate.last_invalidated_at && cycleStatus === "attendance_pending";
  return (
    <div style={{ margin: "12px 20px" }}>
      {showReminder && gate.can_send_reminder && <SendReminder cycleId={cycleId} />}
      {reset && (
        <div className="alert alert-warn" style={{ marginBottom: 8 }}>
          <i className="ti ti-refresh-alert" />
          <span>
            Attendance changed after it was approved, so the approvals were reset on {fmtWhen(gate.last_invalidated_at!)}.
            Attendance must be approved again before payroll can continue.
          </span>
        </div>
      )}
      {gate.blocked && (
        <div className="alert alert-error" style={{ alignItems: "flex-start" }}>
          <i className="ti ti-lock" />
          <div style={{ flex: 1 }}>
            <strong>Final approval and payroll processing are blocked</strong> —{" "}
            {blockSummary(gate)}. Correct the attendance (details above) and decide the pending requests in
            Attendance, or an authorised HR / System Admin user can override with a reason. Nothing is marked absent
            and no LOP is applied automatically.
            {!!gate.pending?.length && (
              <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: 12 }}>
                {gate.pending.map(p => (
                  <li key={p.employee_uuid}>
                    {p.full_name}{p.employee_id ? ` (${p.employee_id})` : ""}: {p.pending_count} pending —{" "}
                    {p.dates.map(d => new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short" })).join(", ")}
                  </li>
                ))}
              </ul>
            )}
            {gate.can_override && (
              <div style={{ marginTop: 8 }}>
                <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(true)}>
                  <i className="ti ti-shield-check" /> Override with reason
                </button>
              </div>
            )}
          </div>
        </div>
      )}
      {gate.override && (
        <div className="alert alert-info" style={{ alignItems: "flex-start" }}>
          <i className="ti ti-shield-check" />
          <div>
            <strong>Attendance override</strong> by {gate.override.by ?? "—"} on {fmtWhen(gate.override.at)}
            {gate.override.employees != null && blockSummary(gate.override) && <> ({blockSummary(gate.override)})</>}
            <div style={{ marginTop: 4 }}>Reason: {gate.override.reason}</div>
          </div>
        </div>
      )}
      {open && <OverrideModal cycleId={cycleId} gate={gate} onClose={() => setOpen(false)}
        onDone={() => { setOpen(false); onChanged(); }} />}
    </div>
  );
}

/** Emails employees (missing attendance / punches, open requests) and approvers (pending
 *  leave, WFH and attendance requests) before payroll. At most once per person per day. */
function SendReminder({ cycleId }: { cycleId: string }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function send() {
    setBusy(true); setMsg(null);
    try {
      const res = await clientApi.post<{ message?: string }>(API.payroll.sendReminder(cycleId), {});
      setMsg({ ok: true, text: res.data?.message ?? "Reminder sent." });
    } catch (e) {
      setMsg({ ok: false, text: (e as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? "Could not send the reminder." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 8 }}>
      <button type="button" className="btn btn-sm btn-ghost" onClick={send} disabled={busy}
        title="Email employees about missing attendance, missing punches and open requests, and approvers about pending requests">
        <i className="ti ti-mail-forward" /> {busy ? "Sending…" : "Send Payroll Reminder"}
      </button>
      {msg && <span style={{ fontSize: 12, color: msg.ok ? "var(--success)" : "var(--error)" }}>{msg.text}</span>}
    </div>
  );
}

function OverrideModal({ cycleId, gate, onClose, onDone }: {
  cycleId: string; gate: AttendanceGateInfo; onClose: () => void; onDone: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const tooShort = reason.trim().length < OVERRIDE_MIN_REASON;

  async function save() {
    setBusy(true); setErr("");
    try {
      await clientApi.post(API.payroll.attendanceOverride(cycleId), { reason: reason.trim() });
      onDone();
    } catch (e) {
      setErr((e as { response?: { data?: { message?: string } } })?.response?.data?.message ?? "Could not record the override.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Override attendance check" onClose={onClose} maxWidth={480}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={save} disabled={busy || tooShort}>
          {busy ? "Saving…" : "Record override"}
        </button>
      </>}>
      {err && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {err}</div>}
      <p style={{ fontSize: 13, marginTop: 0 }}>
        Proceed although {blockSummary(gate)}. Attendance is paid as it stands now — nothing is marked absent, no LOP
        is applied, and requests decided later are not included in this payroll.
      </p>
      <div className="field-group">
        <label className="field-label" htmlFor="att-override-reason">Reason *</label>
        <textarea id="att-override-reason" className="field-input" rows={3} value={reason}
          onChange={e => setReason(e.target.value)}
          placeholder="e.g. Attendance is maintained outside HRMS and verified by the branch" />
        {tooShort && reason && (
          <div className="field-error-msg">At least {OVERRIDE_MIN_REASON} characters.</div>
        )}
      </div>
      <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
        Your name, the time, the reason and the attendance counts are recorded in the audit history. The override lapses
        if attendance changes, and approvals must then be given again.
      </div>
    </Modal>
  );
}
