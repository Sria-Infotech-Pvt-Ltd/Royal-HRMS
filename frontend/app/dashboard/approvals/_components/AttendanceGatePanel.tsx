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
  has_gaps: boolean;
  /** Final approval and payroll processing are refused until corrected or overridden. */
  blocked: boolean;
  can_override: boolean;
  override: {
    by: string | null;
    at: string;
    reason: string;
    employees?: number;
    missing_days?: number;
    incomplete_days?: number;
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

/** Blocked notice with the Override action, the active override's details, and a
 *  notice when approvals were reset because attendance changed after them. */
export default function AttendanceGatePanel({ cycleId, gate, cycleStatus, onChanged }: {
  cycleId: string;
  gate?: AttendanceGateInfo | null;
  cycleStatus?: string;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  if (!gate) return null;
  const reset = gate.last_invalidated_at && cycleStatus === "attendance_pending";
  return (
    <div style={{ margin: "12px 20px" }}>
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
            {gapSummary(gate.employees, gate.missing_days, gate.incomplete_days)}. Correct the attendance (details
            above), or an authorised HR / System Admin user can override with a reason. Nothing is marked absent and no
            LOP is applied automatically.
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
            {gate.override.employees != null && (
              <> ({gapSummary(gate.override.employees, gate.override.missing_days ?? 0, gate.override.incomplete_days ?? 0)})</>
            )}
            <div style={{ marginTop: 4 }}>Reason: {gate.override.reason}</div>
          </div>
        </div>
      )}
      {open && <OverrideModal cycleId={cycleId} gate={gate} onClose={() => setOpen(false)}
        onDone={() => { setOpen(false); onChanged(); }} />}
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
        Proceed although {gapSummary(gate.employees, gate.missing_days, gate.incomplete_days)}. These days are paid as
        they are — nothing is marked absent and no LOP is applied.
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
