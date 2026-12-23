"use client";

// Asks why a requirement is waived for one person (3 to 300 characters, kept in the audit log) and until when. The end date is
// required: it starts 30 days ahead and can be at most 180 days ahead (the server enforces the same).
import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { DEFAULT_WAIVER_DAYS, isoDateFromToday, MAX_REASON_LENGTH, MAX_WAIVER_DAYS, MIN_REASON_LENGTH } from "@/lib/requirementDates";

interface WaiveModalProps {
  personName: string;
  requirementLabel: string;
  isBusy: boolean;
  onConfirm: (reason: string, expiresOn: string) => void;
  onClose: () => void;
}

export default function WaiveModal({ personName, requirementLabel, isBusy, onConfirm, onClose }: WaiveModalProps) {
  const t = useT();
  const [reason, setReason] = useState("");
  const [expiresOn, setExpiresOn] = useState(() => isoDateFromToday(DEFAULT_WAIVER_DAYS));
  const earliest = isoDateFromToday(1);
  const latest = isoDateFromToday(MAX_WAIVER_DAYS);
  const trimmed = reason.trim();
  const isDateValid = expiresOn >= earliest && expiresOn <= latest;
  const isValid = trimmed.length >= MIN_REASON_LENGTH && isDateValid;

  return (
    <Modal
      title={t("Waive {item} for {name}", { item: requirementLabel, name: personName })} onClose={onClose} maxWidth={460} closeDisabled={isBusy}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={isBusy}>{t("Cancel")}</button>
          <button className="btn btn-filled" onClick={() => onConfirm(trimmed, expiresOn)} disabled={isBusy || !isValid}>
            {isBusy ? t("Working…") : t("Waive requirement")}
          </button>
        </>
      }
    >
      <p style={{ fontSize: 13, marginTop: 0 }}>{t("The person can mark attendance without finishing this. Use it when they cannot, for example when they have no camera.")}</p>
      <label className="field-label" htmlFor="requirement-waive-reason">{t("Reason (kept in the audit log)")}</label>
      <textarea id="requirement-waive-reason" className="field-input" rows={3} maxLength={MAX_REASON_LENGTH} value={reason} disabled={isBusy} onChange={event => setReason(event.target.value)} />
      <span style={{ display: "block", fontSize: 12, color: "var(--on-variant)" }}>{t("At least {min} characters.", { min: MIN_REASON_LENGTH })} {t("Do not write medical or other private details.")}</span>
      <div style={{ marginTop: 12 }}>
        <label className="field-label" htmlFor="requirement-waive-expiry">{t("Waiver ends on (required, within {days} days)", { days: MAX_WAIVER_DAYS })}</label>
        <input id="requirement-waive-expiry" className="field-input" type="date" min={earliest} max={latest} value={expiresOn} disabled={isBusy} onChange={event => setExpiresOn(event.target.value)} />
      </div>
    </Modal>
  );
}
