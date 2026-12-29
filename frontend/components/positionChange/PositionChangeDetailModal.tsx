"use client";

// One request, in full: the move, everything the manager entered, the files, and the decision. The buttons are the steps the server
// says this person may take; it checks them again when they are used.

import { useState } from "react";
import LoadingState from "@/components/LoadingState";
import { useToast } from "@/components/ToastProvider";
import RefModal from "@/components/employees/RefModal";
import { useT } from "@/hooks/useI18n";
import { usePositionChangeDetail, type PositionChangeStep } from "@/hooks/usePositionChangeDetail";
import { todayIso } from "@/lib/positionChange";
import type { PositionChangeDetail } from "@/types/positionChange";
import PositionChangeDetailBody from "./PositionChangeDetailBody";
import PositionChangeStepDialog from "./PositionChangeStepDialog";
import "./positionChange.css";

const DONE_MESSAGES: Record<PositionChangeStep, string> = {
  approve: "Request approved.", reject: "Request rejected.", cancel: "Request cancelled.", discard: "Draft discarded.",
};

interface Props {
  requestId: string;
  onClose: () => void;
  /** A step was taken: the list behind has to be read again. */
  onChanged: () => void;
  /** Opens the form on the person's own draft. */
  onEdit: (request: PositionChangeDetail) => void;
}

export default function PositionChangeDetailModal({ requestId, onClose, onChanged, onEdit }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const { request, loading, error, isSaving, stepError, clearStepError, take, download } = usePositionChangeDetail(requestId);
  const [step, setStep] = useState<PositionChangeStep | null>(null);

  async function confirmStep(note: string) {
    if (!step) return;
    const isDone = await take(step, note, t("Could not save. Please try again."));
    onChanged();   // also after a refusal: it usually means that somebody else decided the request
    if (!isDone) return;
    showToast(t(DONE_MESSAGES[step]), "success");
    if (step === "discard") onClose();
    setStep(null);
  }

  async function openFile(file: PositionChangeDetail["documents"][number]) {
    const result = await download(file);
    if (!result.success) showToast(t(result.message ?? "Failed to download file."), "error");
  }

  return (
    <>
      <RefModal
        title={t("Position")} accent={t("change")}
        subtitle={request?.request_number ?? (request ? t("Not submitted yet") : "")}
        onClose={onClose} closeDisabled={step !== null}
        actions={
          <>
            <button type="button" className="rvbtn ghost" onClick={onClose}>{t("Close")}</button>
            {request && <StepButtons request={request} onStep={next => { clearStepError(); setStep(next); }} onEdit={() => onEdit(request)} />}
          </>
        }
      >
        {loading && !request && <LoadingState />}
        {error && !request && <div className="note warn" role="alert">{t(error)}</div>}
        {request && <PositionChangeDetailBody request={request} onOpenFile={openFile} />}
      </RefModal>
      {step && request && (
        <PositionChangeStepDialog step={step} request={request} today={todayIso()} isSaving={isSaving} serverError={stepError} onConfirm={confirmStep} onCancel={() => setStep(null)} />
      )}
    </>
  );
}

function StepButtons({ request, onStep, onEdit }: { request: PositionChangeDetail; onStep: (step: PositionChangeStep) => void; onEdit: () => void }) {
  const t = useT();
  if (request.can_edit) {
    return (
      <>
        <button type="button" className="rvbtn" style={{ color: "var(--crit)" }} onClick={() => onStep("discard")}>{t("Discard Draft")}</button>
        <button type="button" className="rvbtn pri" onClick={onEdit}>{t("Continue Editing")}</button>
      </>
    );
  }
  return (
    <>
      {request.can_cancel && <button type="button" className="rvbtn" style={{ color: "var(--crit)" }} onClick={() => onStep("cancel")}>{request.is_scheduled ? t("Cancel Change") : t("Cancel Request")}</button>}
      {request.can_decide && (
        <>
          <button type="button" className="rvbtn" style={{ color: "var(--crit)" }} onClick={() => onStep("reject")}><i className="ti ti-x" aria-hidden /> {t("Reject")}</button>
          <button type="button" className="rvbtn pri" onClick={() => onStep("approve")}><i className="ti ti-check" aria-hidden /> {t("Approve")}</button>
        </>
      )}
    </>
  );
}
