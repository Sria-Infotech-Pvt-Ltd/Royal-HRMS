"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { EmployeeSalaryConfig } from "@/types/payroll";

const fmt = (n: number | string) =>
  `₹${Number(n).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;

function apiErrors(err: unknown, fallback: string): string[] {
  const data = (err as { response?: { data?: { message?: string; data?: { errors?: string[] } } } })?.response?.data;
  return data?.data?.errors?.length ? data.data.errors : [data?.message ?? fallback];
}

/**
 * Correct a wrongly chosen effective date of a salary revision (date + reason).
 * The server decides whether it is allowed (PATCH employee-salary/<id>/):
 * never used in payroll, between the neighbouring revisions, not before the
 * date of joining and not reaching into finalised payroll.
 */
export default function CorrectEffectiveDateModal({ employeeName, config, onClose, onCorrected }: {
  employeeName: string;
  config: EmployeeSalaryConfig;
  onClose: () => void;
  onCorrected: () => void;
}) {
  const [date, setDate] = useState(config.effective_from);
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  async function save() {
    if (!date || !reason.trim()) { setErrors(["Enter the corrected date and a reason."]); return; }
    setSaving(true);
    try {
      await clientApi.patch(API.payroll.employeeSalaryDetail(config.id), { effective_from: date, reason: reason.trim() });
      onCorrected();
    } catch (err) {
      setErrors(apiErrors(err, "Failed to correct the effective date."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={<><i className="ti ti-calendar-cog" style={{ marginRight: 8 }} />Correct effective date — {employeeName}</>}
      onClose={() => !saving && onClose()}
      closeDisabled={saving}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={saving}>Cancel</button>
          <button className="btn btn-filled" onClick={save} disabled={saving || !date || !reason.trim()}>
            {saving ? <><i className="ti ti-loader-2 animate-spin" /> Saving…</> : <><i className="ti ti-check" /> Correct date</>}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <p style={{ fontSize: 11.5, color: "var(--on-variant)", lineHeight: 1.4, margin: 0 }}>
          For a date chosen by mistake only. The salary amounts and components stay the same. Allowed only if this revision
          has not been used in any payslip, the new date stays between the employee&apos;s other revisions, is not before the
          date of joining and does not reach into finalised payroll. Recompute an open payroll run afterwards.
        </p>
        <div style={{ fontSize: 13 }}>
          Current revision: <strong>{fmt(config.annual_ctc)}/year</strong> from <strong>{config.effective_from}</strong>
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="fix-date">Correct Effective From *</label>
          <input id="fix-date" type="date" className="field-input" value={date} onChange={e => setDate(e.target.value)} />
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="fix-reason">Reason *</label>
          <textarea id="fix-reason" className="field-input" rows={3} maxLength={500} value={reason}
            placeholder="e.g. Wrong date selected; salary applies from the joining date."
            onChange={e => setReason(e.target.value)} />
        </div>
        {errors.map(e => (
          <div key={e} className="alert alert-error" style={{ marginBottom: 0, padding: "8px 12px" }}>
            <i className="ti ti-alert-circle" /><span>{e}</span>
          </div>
        ))}
      </div>
    </Modal>
  );
}
