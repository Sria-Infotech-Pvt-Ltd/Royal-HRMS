"use client";

// The confirmation asked before every step on a request: approve (optional note), reject (reason required), cancel an approved change
// before its date (reason required), withdraw a request HR has not decided, or discard a draft. The server's refusal stays in the
// dialog, with the typed reason, until the person closes it.

import { useState } from "react";
import Modal from "@/components/Modal";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeStep } from "@/hooks/usePositionChangeDetail";
import { formatDate } from "@/lib/formatDate";
import { MAX_REASON_LENGTH } from "@/lib/positionChange";
import type { PositionChangeDetail } from "@/types/positionChange";

interface Wording {
  title: string;
  body: string;
  confirmLabel: string;
  /** Null: this step takes no text. */
  noteLabel: string | null;
  requiredMessage: string | null;
  isDestructive: boolean;
}

/** English texts, translated where they are shown. */
export function stepWording(step: PositionChangeStep, request: PositionChangeDetail, today: string): Wording {
  if (step === "approve") {
    const startsLater = request.effective_date !== null && request.effective_date > today;
    return {
      title: "Approve this position change?", confirmLabel: "Approve", noteLabel: "Note (optional)", requiredMessage: null, isDestructive: false,
      body: startsLater
        ? "{name} moves from {from} to {to}. The position changes automatically on {date}."
        : "{name} moves from {from} to {to}. The position changes now, effective {date}.",
    };
  }
  if (step === "reject") {
    return {
      title: "Reject this position change?", confirmLabel: "Reject Request", noteLabel: "Reason for rejecting", requiredMessage: "Enter the reason for rejecting this request.", isDestructive: true,
      body: "{name} stays in {from}. The manager who raised the request is told the reason.",
    };
  }
  if (step === "discard") {
    return { title: "Discard this draft?", confirmLabel: "Discard Draft", noteLabel: null, requiredMessage: null, isDestructive: true, body: "The draft and its attached files are deleted. This cannot be undone." };
  }
  if (request.is_scheduled) {
    return {
      title: "Cancel this approved change?", confirmLabel: "Cancel Change", noteLabel: "Reason for cancelling", requiredMessage: "Enter the reason for cancelling this approved change.", isDestructive: true,
      body: "{name} stays in {from}. The manager and the employee are told that the change will not take place.",
    };
  }
  return { title: "Cancel this request?", confirmLabel: "Cancel Request", noteLabel: "Reason (optional)", requiredMessage: null, isDestructive: true, body: "HR will not decide it any more. A new request can be raised at any time." };
}

interface Props {
  step: PositionChangeStep;
  request: PositionChangeDetail;
  today: string;
  isSaving: boolean;
  serverError: string;
  onConfirm: (note: string) => void;
  onCancel: () => void;
}

export default function PositionChangeStepDialog({ step, request, today, isSaving, serverError, onConfirm, onCancel }: Props) {
  const t = useT();
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const wording = stepWording(step, request, today);
  const names = { name: request.employee.name, from: request.current_position || "—", to: request.new_position, date: formatDate(request.effective_date) };

  function confirm(event: React.FormEvent) {
    event.preventDefault();
    const missing = wording.requiredMessage && !note.trim() ? t(wording.requiredMessage) : "";
    setProblem(missing);
    if (!missing) onConfirm(note.trim());
  }

  return (
    <Modal title={t(wording.title)} onClose={onCancel} closeDisabled={isSaving} maxWidth={480}>
      <form onSubmit={confirm} style={{ display: "grid", gap: 12 }}>
        <p className="pcr-text">{t(wording.body, names)}</p>
        {wording.noteLabel && (
          <div className="f">
            <label htmlFor="pcr-step-note">{t(wording.noteLabel)} {wording.requiredMessage && <span className="req">*</span>}</label>
            <textarea id="pcr-step-note" className="finput pcr-area" rows={3} maxLength={MAX_REASON_LENGTH} value={note} onChange={event => setNote(event.target.value)} />
          </div>
        )}
        <FieldError message={problem || (serverError && t(serverError))} />
        <div className="footacts" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="rvbtn ghost" onClick={onCancel} disabled={isSaving}>{t("Go Back")}</button>
          <button type="submit" className={`rvbtn ${wording.isDestructive ? "danger" : "pri"}`} disabled={isSaving}>{isSaving ? t("Working…") : t(wording.confirmLabel)}</button>
        </div>
      </form>
    </Modal>
  );
}
