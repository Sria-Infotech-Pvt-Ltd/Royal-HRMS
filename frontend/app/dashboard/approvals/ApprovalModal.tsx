"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import FieldError from "@/components/shared/FieldError";
import { useApprovalEmail, type ApprovalAction, type ApprovalKind } from "@/hooks/useApprovalEmail";
import { useT } from "@/hooks/useI18n";
import { ApprovalEmailSection } from "./_components/ApprovalEmailSection";

/** The server caps remarks at this length (services_expense_decision.MAX_REMARKS_LENGTH). */
const MAX_REMARKS_LENGTH = 1000;

interface Props {
  action:        ApprovalAction;
  itemLabel:     string;
  employeeName:  string;
  employeeEmail?: string;
  kind?:         ApprovalKind;
  /** The LeaveRequest id / expense_number this modal is acting on, so the server can fill in every real template
   *  variable for this record (see lib/api/endpoints.ts settings.resolveTemplateContext). */
  entityId?:     string | number;
  autoVars?:     Record<string, string>;
  onConfirm:     (remarks: string, templateName?: string, extraContext?: Record<string, string>) => void;
  onClose:       () => void;
  saving:        boolean;
}

/**
 * Approve or reject one leave / expense request. Approving, or rejecting an expense, offers the employee's email
 * (template, its fields and a preview; the typed reason fills the template's {remarks}). A leave rejection needs no
 * choice here: the server emails it with the reason itself.
 */
export function ApprovalModal({
  action, itemLabel, employeeName, employeeEmail, kind, entityId, autoVars, onConfirm, onClose, saving,
}: Props) {
  const t = useT();
  const isApprove = action === "approve";
  const offersEmail = isApprove || kind === "expense";
  const [remarks, setRemarks] = useState("");
  const [remarksError, setRemarksError] = useState("");
  const email = useApprovalEmail({
    enabled: offersEmail, action, kind, entityId, employeeName, employeeEmail, autoVars, remarks,
  });

  function handleConfirm() {
    // Rejecting needs a reason: say so beside the field instead of leaving a dead button.
    if (!isApprove && !remarks.trim()) {
      setRemarksError(t("A reason is required to reject."));
      return;
    }
    if (offersEmail) onConfirm(remarks, email.selected?.name, email.context);
    else onConfirm(remarks);
  }

  const sendsEmail = offersEmail && !!email.selected;
  const confirmLabel = isApprove
    ? (sendsEmail ? t("Approve & Send Email") : t("Approve"))
    : (sendsEmail ? t("Reject & Send Email") : t("Reject"));

  const remarksField = (
    <div className={`field-group${!isApprove && offersEmail ? " mb-16" : ""}`}>
      <label className="field-label" htmlFor="approval-remarks">
        {t("Remarks")} {!isApprove && <span style={{ color: "var(--error)" }}>*</span>}
      </label>
      <textarea
        id="approval-remarks"
        className="field-input"
        rows={3}
        maxLength={MAX_REMARKS_LENGTH}
        placeholder={isApprove ? t("Optional notes for the record…") : t("Reason for rejection (required)")}
        value={remarks}
        onChange={e => { setRemarks(e.target.value); setRemarksError(""); }}
        style={{ resize: "vertical" }}
      />
      <FieldError message={remarksError} />
    </div>
  );

  return (
    <Modal
      title={t("{action} — {item}", { action: isApprove ? t("Approve") : t("Reject"), item: itemLabel })}
      onClose={onClose}
      maxWidth={offersEmail ? 700 : 480}
      footer={
        <>
          <button className="btn btn-ghost" suppressHydrationWarning onClick={onClose} disabled={saving}>
            {t("Cancel")}
          </button>
          <button
            className={`btn ${isApprove ? "btn-success" : "btn-danger"}`}
            suppressHydrationWarning
            disabled={saving || (offersEmail && email.hasUnfilledVars)}
            onClick={handleConfirm}
          >
            {saving
              ? <><i className="ti ti-loader-2 spin" /> {t("Saving…")}</>
              : <><i className={`ti ${isApprove ? "ti-check" : "ti-x"}`} /> {confirmLabel}</>}
          </button>
        </>
      }
    >
      {email.failed && (
        <div className="alert alert-error mb-16">
          <i className="ti ti-alert-circle" /><div>{t("Could not load email templates.")}</div>
        </div>
      )}

      {!isApprove && (
        <>
          <div className="alert alert-warn mb-16">
            <i className="ti ti-alert-triangle" />
            <div>{t("This request will be rejected. The employee will be notified.")}</div>
          </div>
          {remarksField}
        </>
      )}

      {offersEmail && (
        <ApprovalEmailSection email={email} employeeName={employeeName} employeeEmail={employeeEmail} />
      )}

      {isApprove && remarksField}
    </Modal>
  );
}
