"use client";

// Asks for the written reason every Smart Geo change needs (3 to 300 characters; the server keeps it in the audit log),
// then confirms. Used for switching people on or off, giving a phone code and removing a phone.
import { useId, useState, type ReactNode } from "react";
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
  const fieldId = useId();
  const [reason, setReason] = useState("");
  const [isTouched, setIsTouched] = useState(false);
  const trimmed = reason.trim();
  const isValid = trimmed.length >= MIN_REASON;
  const hasError = isTouched && !isValid;
  const whyDisabled = t("Write a reason of at least {min} characters to continue.", { min: MIN_REASON });

  return (
    <Modal
      title={title} onClose={onClose} maxWidth={440}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={isBusy}>{t("Cancel")}</button>
          <button
            className={`btn btn-filled${isDanger ? " btn-danger" : ""}`} onClick={() => onConfirm(trimmed)} disabled={isBusy || !isValid}
            title={isValid ? undefined : whyDisabled} aria-describedby={isValid ? undefined : `${fieldId}-why`}
          >
            {isBusy ? <><i className="ti ti-loader-2" /> {t("Working…")}</> : confirmLabel}
          </button>
        </>
      }
    >
      <div style={{ fontSize: 13, marginBottom: 12 }}>{intro}</div>
      <label className="field-label" htmlFor={fieldId}>
        {t("Reason")} <span aria-hidden="true" style={{ color: "var(--error, #c62828)", fontWeight: 700 }}>*</span>{" "}
        <span style={{ fontSize: 11, fontWeight: 600, color: "var(--error, #c62828)" }}>({t("Required")})</span>
      </label>
      <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 6 }}>
        {t("Every Smart Geo change is recorded in the audit log with who did it and why, so it can be reviewed later.")}
      </div>
      <textarea
        id={fieldId} className="field-input" rows={3} maxLength={MAX_REASON} value={reason} disabled={isBusy} autoFocus required
        aria-required="true" aria-invalid={hasError} aria-describedby={`${fieldId}-hint${hasError ? ` ${fieldId}-error` : ""}`}
        style={hasError ? { borderColor: "var(--error, #c62828)" } : undefined}
        onChange={event => { setReason(event.target.value); setIsTouched(true); }} onBlur={() => setIsTouched(true)}
      />
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 12, marginTop: 4 }}>
        <span id={`${fieldId}-hint`} style={{ color: "var(--on-variant)" }}>{t("Do not write medical or other private details.")}</span>
        <span aria-live="off" style={{ color: "var(--on-variant)", whiteSpace: "nowrap" }}>{reason.length} / {MAX_REASON}</span>
      </div>
      {hasError && (
        <div id={`${fieldId}-error`} role="alert" style={{ fontSize: 12, color: "var(--error, #c62828)", fontWeight: 600, marginTop: 4 }}>
          {t("Please write at least {min} characters.", { min: MIN_REASON })}
        </div>
      )}
      {!isValid && <div id={`${fieldId}-why`} style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 8 }}>{whyDisabled}</div>}
    </Modal>
  );
}
