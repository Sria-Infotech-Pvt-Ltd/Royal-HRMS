"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import type { ApiDocumentSubmission, DocumentCategory, DocumentChanges } from "@/hooks/useMyDocuments";
import DocumentFileField, { CONTROL_HEIGHT } from "./DocumentFileField";
import { CATEGORY_OPTIONS } from "./documentCategories";

interface Props {
  document: ApiDocumentSubmission;
  saving: boolean;
  error: string | null;
  onSave: (changes: DocumentChanges) => void;
  onClose: () => void;
}

/** Corrects one of the employee's own documents until HR has verified it. A document that came with onboarding keeps its type, so only its
 * file can be replaced; proof of a tax declaration keeps its category. */
export default function EditDocumentModal({ document: entry, saving, error, onSave, onClose }: Props) {
  const t = useT();
  const [category, setCategory] = useState<DocumentCategory>(entry.category);
  const [expiryDate, setExpiryDate] = useState(entry.expiry_date ?? "");
  const [dateText, setDateText] = useState(entry.expiry_date ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [fileProblem, setFileProblem] = useState<string | null>(null);
  const isFromOnboarding = entry.source === "onboarding";
  const changes: DocumentChanges = {
    ...(category !== entry.category ? { category } : {}),
    ...(expiryDate !== (entry.expiry_date ?? "") ? { expiry_date: expiryDate || null } : {}),
    ...(file ? { file } : {}),
  };
  const hasChanges = Object.keys(changes).length > 0;
  const isDateUnfinished = dateText !== "" && expiryDate === "";   // must not be taken for "no expiry date"

  return (
    <Modal
      title={t("Edit {title}", { title: entry.title })} onClose={onClose} closeDisabled={saving} maxWidth={520}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={saving}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={() => onSave(changes)} disabled={saving || !hasChanges || isDateUnfinished}>{saving ? t("Saving…") : t("Save")}</button>
        </>
      }
    >
      {(fileProblem || error) && <div className="alert alert-error" role="alert" style={{ marginBottom: 12 }}>{fileProblem ?? error}</div>}
      <p className="hint" style={{ margin: "0 0 14px" }}>{t("After you save, HR verifies the document again.")}</p>
      {!isFromOnboarding && !entry.tax_item && (
        <div className="field-group">
          <label className="field-label" htmlFor="edit-document-category">{t("Document category")}</label>
          <select id="edit-document-category" className="field-input field-select" style={{ height: CONTROL_HEIGHT }} value={category} disabled={saving}
            onChange={event => setCategory(event.target.value as DocumentCategory)}>
            {CATEGORY_OPTIONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
          </select>
        </div>
      )}
      {!isFromOnboarding && (
        <div className="field-group">
          <label className="field-label" htmlFor="edit-document-expiry">{t("Expiry date (if applicable)")}</label>
          <DateInput id="edit-document-expiry" className="field-input" style={{ height: CONTROL_HEIGHT }} value={expiryDate} disabled={saving} onChange={setExpiryDate} onTextChange={setDateText} />
        </div>
      )}
      <DocumentFileField inputId="edit-document-file" label={t("New file (leave empty to keep {file_name})", { file_name: entry.file_name })} file={file} onChange={setFile} onProblem={setFileProblem} />
    </Modal>
  );
}
