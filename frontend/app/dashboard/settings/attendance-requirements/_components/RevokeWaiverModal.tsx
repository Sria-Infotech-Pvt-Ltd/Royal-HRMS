"use client";

// Asks why a waiver is being undone (3 to 300 characters, kept in the audit log).
import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { MAX_REASON_LENGTH, MIN_REASON_LENGTH } from "@/lib/requirementDates";

interface RevokeWaiverModalProps {
  personName: string;
  requirementLabel: string;
  isBusy: boolean;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}

export default function RevokeWaiverModal({ personName, requirementLabel, isBusy, onConfirm, onClose }: RevokeWaiverModalProps) {
  const t = useT();
  const [reason, setReason] = useState("");
  const trimmed = reason.trim();

  return (
    <Modal
      title={t("Undo the {item} waiver for {name}", { item: requirementLabel, name: personName })} onClose={onClose} maxWidth={440} closeDisabled={isBusy}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={isBusy}>{t("Cancel")}</button>
          <button className="btn btn-filled" onClick={() => onConfirm(trimmed)} disabled={isBusy || trimmed.length < MIN_REASON_LENGTH}>
            {isBusy ? t("Working…") : t("Undo waiver")}
          </button>
        </>
      }
    >
      <label className="field-label" htmlFor="requirement-revoke-reason">{t("Reason (kept in the audit log)")}</label>
      <textarea id="requirement-revoke-reason" className="field-input" rows={3} maxLength={MAX_REASON_LENGTH} value={reason} disabled={isBusy} onChange={event => setReason(event.target.value)} />
      <span style={{ display: "block", fontSize: 12, color: "var(--on-variant)" }}>{t("At least {min} characters.", { min: MIN_REASON_LENGTH })} {t("Do not write medical or other private details.")}</span>
    </Modal>
  );
}
