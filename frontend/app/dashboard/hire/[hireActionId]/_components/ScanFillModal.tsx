"use client";

// "Scan & fill": reads one document on our own server and shows what was found next to what is on record. Nothing is filled in until
// somebody ticks it. Used by the hire wizard and by Edit full record, also right after a readable document was uploaded.

import { useState } from "react";
import Modal from "@/components/Modal";
import FoundDetails from "@/components/documents/FoundDetails";
import { useT } from "@/hooks/useI18n";
import { READABLE_DOCUMENTS, suggestedFields } from "@/lib/documentReading";
import type { DocumentReadingState, DocumentResult } from "@/types/documentReading";
import "@/components/documents/documentReading.css";

export interface DocumentToRead { file: File; documentType: string }

interface Props {
  state: DocumentReadingState;
  result: DocumentResult | null;
  isBusy: boolean;
  error: string;
  /** A document that was just uploaded: it only needs the consent, not another file. */
  chosen?: DocumentToRead | null;
  onRead: (file: File, documentType: string, hasConsent: boolean) => void;
  onApply: (fields: string[]) => void;
  onClose: () => void;
}

export default function ScanFillModal({ state, result, isBusy, error, chosen = null, onRead, onApply, onClose }: Props) {
  const t = useT();
  const [documentType, setDocumentType] = useState(chosen?.documentType ?? "pan_card");
  const [file, setFile] = useState<File | null>(chosen?.file ?? null);
  const [isAgreed, setIsAgreed] = useState(false);
  /** What was ticked by hand; until then the empty fields are ticked. Belongs to one reading. */
  const [ticked, setTicked] = useState<{ token: string; fields: string[] } | null>(null);
  const selected = result ? (ticked?.token === result.token ? ticked.fields : suggestedFields(result.fields)) : [];
  const canRead = file !== null && (state.has_consent || isAgreed) && !isBusy;

  return (
    <Modal
      title={<><i className="ti ti-scan" style={{ color: "var(--primary)" }} aria-hidden="true" /> {t("Scan & fill")}</>}
      onClose={onClose} closeDisabled={isBusy} zIndex={1100} maxWidth={680}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={isBusy}>{chosen ? t("Not now") : t("Cancel")}</button>
          {result && result.fields.length > 0
            ? <button type="button" className="btn btn-filled" onClick={() => onApply(selected)} disabled={isBusy || selected.length === 0}>{t("Fill in the ticked details")}</button>
            : <button type="button" className="btn btn-filled" onClick={() => file && onRead(file, documentType, isAgreed)} disabled={!canRead}>
                {isBusy ? <><i className="ti ti-loader-2 spin" aria-hidden="true" /> {t("Reading…")}</> : t("Read document")}
              </button>}
        </>
      }
    >
      <p className="hint" style={{ marginBottom: 12 }}>
        {t("The document is read on your company's own server and is not sent anywhere else. Only what is printed on it is shown, and nothing is filled in until you tick it.")}
      </p>
      {!state.can_read_pictures && <div className="note warn" style={{ marginBottom: 12 }}>{t("Photos and scans cannot be read on this server yet. A PDF with real text can.")}</div>}

      {!state.has_consent && (
        <label className="docread-consent">
          <input type="checkbox" checked={isAgreed} onChange={event => setIsAgreed(event.target.checked)} />
          <span>{t("The person agreed that their identity and bank documents are read to fill in their record. I record this consent on their behalf.")}</span>
        </label>
      )}

      <div className="g2">
        <div className="f">
          <label htmlFor="docread-type">{t("Document")}</label>
          <select id="docread-type" className="finput" value={documentType} disabled={isBusy || chosen !== null} onChange={event => setDocumentType(event.target.value)}>
            {READABLE_DOCUMENTS.map(entry => <option key={entry.key} value={entry.key}>{t(entry.label)}</option>)}
          </select>
        </div>
        <div className="f">
          <label>{t("File")}</label>
          <label className="filebtn" style={{ width: "100%", justifyContent: "center" }}>
            <i className="ti ti-upload" aria-hidden="true" /> {file ? file.name : t("Choose a PDF, JPG or PNG")}
            <input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" disabled={isBusy}
              onChange={event => { const next = event.target.files?.[0]; event.target.value = ""; if (next) setFile(next); }} />
          </label>
        </div>
      </div>

      {error && <div className="note warn" role="alert" style={{ marginTop: 12 }}>{error}</div>}
      {result && <FoundDetails fields={result.fields} selected={selected} onChange={fields => setTicked({ token: result.token, fields })} />}
    </Modal>
  );
}
