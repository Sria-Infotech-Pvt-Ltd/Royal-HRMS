"use client";

import { useT } from "@/hooks/useI18n";
import { formatDateTime } from "@/lib/formatDate";
import type { DocumentReadingState } from "@/types/documentReading";
import "./documentReading.css";

interface Props {
  state: DocumentReadingState;
  isBusy: boolean;
  onOpenReader: () => void;
  onWithdraw: () => void;
}

/** Above the government IDs: read them from a document, and the record of the person's consent to that. */
export default function DocumentConsentBar({ state, isBusy, onOpenReader, onWithdraw }: Props) {
  const t = useT();
  const last = state.consent_history[0];
  return (
    <div className="docread-bar">
      <i className="ti ti-scan" aria-hidden="true" style={{ color: "var(--primary)", fontSize: 18 }} />
      <p>
        {t("Fill in these details from a PAN card, Aadhaar card, passport or cancelled cheque.")}{" "}
        {last && (last.action === "given"
          ? t("Consent recorded by {name} on {date}.", { name: last.recorded_by || "—", date: formatDateTime(last.created_at) })
          : t("Consent withdrawn on {date}.", { date: formatDateTime(last.created_at) }))}
        {!state.is_ready && ` ${t("Until the pending database update is applied, consent is noted in the audit log only and filled-in fields stay editable.")}`}
      </p>
      {state.has_consent && <button type="button" className="hw-link" disabled={isBusy} onClick={onWithdraw}>{t("Withdraw consent")}</button>}
      <button type="button" className="btn btn-ghost btn-sm" onClick={onOpenReader}><i className="ti ti-scan" aria-hidden="true" /> {t("Read document")}</button>
    </div>
  );
}
