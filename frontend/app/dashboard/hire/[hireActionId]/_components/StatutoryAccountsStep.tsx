"use client";

import { useEffect, useRef, type ReactNode } from "react";
import SecretNumberField from "@/components/documents/SecretNumberField";
import DocUploadButton, { type HireDocument } from "@/components/DocUploadButton";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { isHiddenNumber } from "@/lib/documentReading";
import { NUMBER_RULES, type NumberField } from "@/lib/statutoryNumbers";
import BankAccountSection from "./BankAccountSection";
import GovernmentIdsSection from "./GovernmentIdsSection";
import { markField, type FieldLocks, type StatutoryDraft, type StatutoryFieldsProps } from "./statutoryDraft";

export { EMPTY_STATUTORY, type StatutoryDraft } from "./statutoryDraft";

function Toggle({ value, onChange, label }: { value: string; onChange: (value: string) => void; label: string }) {
  const t = useT();
  return (
    <div className="togline" style={{ marginBottom: 14 }}>
      <span>{label}</span>
      <div className="seg">
        {["true", "false"].map(answer => (
          <button key={answer} type="button" onClick={() => onChange(answer)} aria-pressed={value === answer}>{answer === "true" ? t("Yes") : t("No")}</button>
        ))}
      </div>
    </div>
  );
}

interface Props {
  value: StatutoryDraft;
  onChange: (value: StatutoryDraft) => void;
  documents: HireDocument[];
  uploading?: string | null;
  docError?: string;
  /** Pass both to upload the PAN / Aadhaar / passport files from this step (Edit full record does). Leave them out and this step shows
   *  only the numbers: the Hire wizard uploads every document once, on its Documents step, so nothing is asked for twice. */
  onUploadDoc?: (documentType: string, file: File) => void;
  onDeleteDoc?: (document: HireDocument) => void;
  /** Messages for fields that failed the step's checks, by field key. */
  errors?: Record<string, string>;
  /** Edit full record only: the stored numbers in their hidden form. A box left empty keeps what is stored. */
  onFile?: StatutoryFieldsProps["onFile"];
  /** Fields that were read from a document. */
  locks?: FieldLocks;
  /** Fetches one full number; left out when the signed-in person may not see them. */
  onReveal?: (field: NumberField) => Promise<string>;
  /** Above the fields: reading a document and the consent record. */
  topSlot?: ReactNode;
}

export default function StatutoryAccountsStep({ value, onChange, documents, uploading = null, docError = "", onUploadDoc, onDeleteDoc, errors = {}, onFile = {}, locks, onReveal, topSlot }: Props) {
  const t = useT();
  // The newest form values. A change is merged into THESE, never into the `value` this render happened to receive: the IFSC lookup
  // answers seconds later, and a merge into the older `value` wiped every field typed while it was running. The ref is refreshed
  // after every render and updated at once by each change, so two changes made in the same moment add up.
  const latest = useRef(value);
  useEffect(() => { latest.current = value; });
  function update(patch: Partial<StatutoryDraft>) {
    latest.current = { ...latest.current, ...patch };
    onChange(latest.current);
  }
  const lockFor: StatutoryFieldsProps["lockFor"] = field => {
    const row = locks?.rows[field];
    return row && locks && !locks.reasons[field] ? { row, onReason: reason => locks.onReason(field, reason) } : undefined;
  };
  const revealFor: StatutoryFieldsProps["revealFor"] = field => (onReveal ? () => onReveal(field) : undefined);
  const fields: StatutoryFieldsProps = { value, onPatch: update, errors, onFile, lockFor, revealFor };

  function renderDocument(documentType: string, label: string) {
    if (!onUploadDoc || !onDeleteDoc) return null;
    return (
      <div style={{ marginTop: 6 }}>
        <DocUploadButton documentType={documentType} label={t(label)} existing={documents.find(entry => entry.document_type === documentType)}
          uploading={uploading === documentType} onUpload={onUploadDoc} onDelete={onDeleteDoc} />
      </div>
    );
  }

  const errorRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (docError) errorRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [docError]);

  return (
    <div className="mstep on">
      <div className="note warn" style={{ marginBottom: 16 }}>
        <b>{t("Handled as sensitive data")}</b>
        {t("Government IDs and bank details are stored encrypted, masked in the UI by default, and every reveal is written to the audit log.")}
      </div>
      {topSlot}
      {docError && <div ref={errorRef} className="alert alert-error mb-16"><i className="ti ti-alert-circle" /><div>{docError}</div></div>}

      <GovernmentIdsSection {...fields} renderDocument={renderDocument} />

      <div className="divider" />
      <div className="sechead">{t("PROVIDENT FUND")}</div>
      <Toggle label={t("Covered under PF")} value={value.pf_covered} onChange={pf_covered => update({ pf_covered })} />
      <div className="g3">
        <div {...markField("uan_number", errors)}>
          <SecretNumberField label={t("UAN")} value={value.uan_number} onChange={uan_number => update({ uan_number })}
            rule={{ ...NUMBER_RULES.uan_number, placeholder: t("12 digits, if available") }} onFile={onFile.uan_number} error={errors.uan_number} onReveal={revealFor("uan_number")}>
            {value.uan_number !== "" && !isHiddenNumber(value.uan_number) && value.uan_number.length !== 12 && !errors.uan_number && (
              <div className="hint" style={{ color: "var(--error)" }}>{t("UAN must be 12 digits")}</div>
            )}
            {value.uan_number === "" && !onFile.uan_number && <div className="hint">{t("Leave blank for a first job — EPFO will allot one.")}</div>}
          </SecretNumberField>
        </div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("ESI")}</div>
      <Toggle label={t("Covered under ESI")} value={value.esi_covered} onChange={esi_covered => update({ esi_covered })} />
      {value.esi_covered === "true" && (
        <div className="g3">
          <div {...markField("esi_number", errors)}>
            <label>{t("ESI number")}</label>
            <input value={value.esi_number} onChange={event => update({ esi_number: event.target.value.replace(/\D/g, "") })} placeholder={t("10 digits, if available")} maxLength={10} className="finput" />
            <FieldError message={errors.esi_number} />
          </div>
        </div>
      )}

      <div className="divider" />
      <BankAccountSection {...fields} getLatest={() => latest.current} />
    </div>
  );
}
