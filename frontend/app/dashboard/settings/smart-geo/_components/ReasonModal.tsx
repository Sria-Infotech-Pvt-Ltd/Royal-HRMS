"use client";

// Asks for the written reason every Smart Geo change needs (3 to 300 characters; the server keeps it in the audit log),
// then confirms. Used for switching people on or off, giving a phone code and removing a phone.
import { useState, type ReactNode } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";

const MIN_REASON = 3;
const MAX_REASON = 300;

interface ReasonModalProps {
  title: string;
  intro: ReactNode;
  confirmLabel: string;
  isDanger?: boolean;
  isBusy: boolean;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}

export default function ReasonModal({ title, intro, confirmLabel, isDanger = false, isBusy, onConfirm, onClose }: ReasonModalProps) {
  const t = useT();
  const [reason, setReason] = useState("");
  const trimmed = reason.trim();
  const isValid = trimmed.length >= MIN_REASON;

  return (
    <Modal
      title={title} onClose={onClose} maxWidth={440}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={isBusy}>{t("Cancel")}</button>
          <button className={`btn btn-filled${isDanger ? " btn-danger" : ""}`} onClick={() => onConfirm(trimmed)} disabled={isBusy || !isValid}>
            {isBusy ? <><i className="ti ti-loader-2" /> {t("Working…")}</> : confirmLabel}
          </button>
        </>
      }
    >
      <div style={{ fontSize: 13, marginBottom: 12 }}>{intro}</div>
      <label className="field-label" htmlFor="smart-geo-reason">{t("Reason (kept in the audit log)")}</label>
      <textarea
        id="smart-geo-reason" className="field-input" rows={3} maxLength={MAX_REASON} value={reason} disabled={isBusy}
        onChange={event => setReason(event.target.value)}
      />
      <span style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("At least {min} characters.", { min: MIN_REASON })}</span>
    </Modal>
  );
}
