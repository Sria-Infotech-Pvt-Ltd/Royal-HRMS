"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { documentLabel, MAX_REASON_LENGTH, MIN_REASON_LENGTH } from "@/lib/documentReading";
import { formatDate } from "@/lib/formatDate";
import type { DocumentReadingRow } from "@/types/documentReading";
import "./documentReading.css";

export interface DocumentLock {
  row: DocumentReadingRow;
  /** Opens the field for a correction; the reason is stored with it. */
  onReason: (reason: string) => void;
}

/** Under a field that was filled in from a document: where it came from, and how to correct it. */
export default function DocumentLockNote({ lock }: { lock?: DocumentLock }) {
  const t = useT();
  const [isAsking, setIsAsking] = useState(false);
  const [reason, setReason] = useState("");
  if (!lock) return null;
  if (!isAsking) {
    return (
      <div className="hint docread-lock">
        <i className="ti ti-lock" aria-hidden="true" />
        <span>{t("Read from {document} on {date}.", { document: t(documentLabel(lock.row.document_type)), date: formatDate(lock.row.read_at) })}</span>
        <button type="button" className="hw-link" onClick={() => setIsAsking(true)}>{t("Correct")}</button>
      </div>
    );
  }
  const typed = reason.trim();
  return (
    <div className="docread-reason">
      <input className="finput" value={reason} maxLength={MAX_REASON_LENGTH} autoFocus onChange={event => setReason(event.target.value)}
        placeholder={t("Why does this need correcting?")} aria-label={t("Reason for the correction")} />
      <button type="button" className="btn btn-ghost btn-sm" disabled={typed.length < MIN_REASON_LENGTH} onClick={() => lock.onReason(typed)}>{t("Continue")}</button>
      <button type="button" className="hw-link" onClick={() => setIsAsking(false)}>{t("Cancel")}</button>
    </div>
  );
}
