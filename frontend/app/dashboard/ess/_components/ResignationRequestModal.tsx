"use client";

// Self-service "Resignation request" modal for the ESS "Employment" tab —
// deliberately NOT app/dashboard/separation/_components/SeparationFormModal.tsx,
// which is the full HR/admin-facing form (create/edit modes, employee picker,
// file upload, multi-column grids used by Separation & Exit and by
// profile/_components/SeparationCard.tsx). This is a focused, employee-only
// shape with exactly the fields an employee filing their own resignation
// needs, submitted through the same real endpoint (POST /separation/requests/,
// separation_type='resignation') those other entry points already use.
//
// The backend's `reason` field is a fixed choice enum (see
// SEPARATION_REASON_CHOICES in apps/hrms/models.py) with a free-text
// `reason_note` required only when reason='other' — there is no free-text
// "reason" column. Rather than reproduce that whole choice list here (which
// the reference design doesn't show), this always submits reason='other'
// and carries the employee's own words in `reason_note`, exactly like the
// 'other' path already supported by the full separation form.

import { tr } from "@/lib/i18n/tr";
import { useState } from "react";
import RequestModal from "@/components/RequestModal";
import ConfirmModal from "@/components/ConfirmModal";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import DateInput from "@/components/shared/DateInput";

interface Props {
  /** The notice the employee has to give, from their terms; undefined until it is known. The server sets it in any case. */
  noticePeriodDays: number | undefined;
  onClose: () => void;
  onSubmitted: () => void;
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function ResignationRequestModal({ noticePeriodDays, onClose, onSubmitted }: Props) {
  const [lastDay, setLastDay] = useState("");
  const [reason, setReason] = useState("");
  const [handoverNotes, setHandoverNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showConfirm, setShowConfirm] = useState(false);

  function validate(): boolean {
    setError(null);
    if (!lastDay) { setError(tr("Please select your proposed last day.")); return false; }
    if (lastDay < todayIso()) { setError(tr("Your proposed last day cannot be in the past.")); return false; }
    if (reason.trim().length < 10) { setError(tr("Please describe your reason in at least 10 characters.")); return false; }
    return true;
  }

  async function handleSubmit() {
    if (validate()) setShowConfirm(true);
  }

  async function confirmSubmit() {
    setShowConfirm(false);
    setSubmitting(true);
    try {
      await clientApi.post(API.separation.list, {
        separation_type: "resignation",
        reason: "other",
        reason_note: reason.trim(),
        request_date: todayIso(),
        proposed_last_working_day: lastDay,
        comments: handoverNotes.trim(),
      });
      onSubmitted();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
      setError(msg ?? tr("Failed to submit request. Please try again."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
    <RequestModal
      title={<><i className="ti ti-logout" /> {tr("Resignation request")}</>}
      onClose={onClose}
      onSubmit={handleSubmit}
      submitting={submitting}
      error={error}
    >
      <div className="form-row cols-2 mb-16">
        <div className="field-group">
          <label className="field-label">{tr("Proposed last day")}</label>
          <DateInput className="field-input" min={todayIso()} value={lastDay} onChange={isoDate => setLastDay(isoDate)} />
        </div>
        <div className="field-group">
          <label className="field-label">{tr("Notice period")}</label>
          <input className="field-input" readOnly aria-label={tr("Notice period")} value={noticePeriodDays === undefined ? "" : tr("{days} days", { days: noticePeriodDays })} />
          <p style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 3 }}>{tr("From your employment terms. HR can agree to another period.")}</p>
        </div>
      </div>
      <div className="field-group mb-16">
        <label className="field-label">{tr("Reason")}</label>
        <textarea
          className="field-input"
          rows={3}
          value={reason}
          onChange={e => setReason(e.target.value)}
          placeholder={tr("Describe your reason")}
        />
      </div>
      <div className="field-group">
        <label className="field-label">{tr("Handover notes")}</label>
        <textarea
          className="field-input"
          rows={3}
          value={handoverNotes}
          onChange={e => setHandoverNotes(e.target.value)}
          placeholder={tr("Key responsibilities and handover plan")}
        />
      </div>
    </RequestModal>

    {showConfirm && (
      <ConfirmModal
        title={tr("Submit this resignation request?")}
        body={noticePeriodDays === undefined
          ? tr("This submits a formal resignation with a proposed last day of {lastDay} for HR approval.", { lastDay })
          : tr("This submits a formal resignation with a proposed last day of {lastDay} ({noticePeriodDays}-day notice) for HR approval.", { lastDay, noticePeriodDays })}
        confirmLabel={tr("Submit Resignation")}
        danger
        saving={submitting}
        onConfirm={confirmSubmit}
        onCancel={() => setShowConfirm(false)}
      />
    )}
    </>
  );
}
