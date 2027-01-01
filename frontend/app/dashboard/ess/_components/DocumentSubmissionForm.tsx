"use client";

// The "submit a document for verification" form of the ESS Documents tab.
// The picked file is uploaded on submit. Before that, "View" opens the local
// file so the employee can confirm it is the right one; after submitting, the
// list below opens the stored copy.

import { useState } from "react";
import type { DocumentCategory, DocumentSubmissionInput } from "@/hooks/useMyDocuments";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import DocumentFileField, { CONTROL_HEIGHT } from "./DocumentFileField";
import { CATEGORY_OPTIONS } from "./documentCategories";

interface Props {
  submitting: boolean;
  submitError: string | null;
  onSubmit: (input: DocumentSubmissionInput) => Promise<boolean>;
}

export default function DocumentSubmissionForm({ submitting, submitError, onSubmit }: Props) {
  const t = useT();
  const [category, setCategory]     = useState<DocumentCategory | "">("");
  const [expiryDate, setExpiryDate] = useState("");
  const [file, setFile]             = useState<File | null>(null);
  const [formError, setFormError]   = useState<string | null>(null);

  async function handleSubmit() {
    setFormError(null);
    if (!category) {
      setFormError(t("Please choose a document category."));
      return;
    }
    if (!file) {
      setFormError(t("Please choose a file."));
      return;
    }
    const isSubmitted = await onSubmit({ category, file, expiry_date: expiryDate || null });
    if (isSubmitted) {
      setCategory("");
      setExpiryDate("");
      setFile(null);
    }
  }

  return (
    <div className={`upload-zone${file ? " upload-zone--active" : ""}`} style={{ marginBottom: 20, cursor: "default" }}>
      <i className="ti ti-cloud-upload" />
      <p style={{ fontWeight: 600, color: "var(--on-bg)", marginBottom: 2 }}>
        {t("Submit a document for verification")}
      </p>
      <small style={{ display: "block", marginBottom: 20 }}>
        {t("HR will review your document and mark it verified or rejected. You can view, edit or delete it below until it is verified.")}
      </small>

      <div style={{ maxWidth: 880, margin: "0 auto", textAlign: "left" }}>
        {(formError || submitError) && (
          <div className="alert alert-error" style={{ marginBottom: 16 }}>
            {formError ?? submitError}
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 220px), 1fr))", gap: 16 }}>
          <div className="field-group">
            <label className="field-label">{t("Document category")}</label>
            <select
              className="field-input field-select"
              style={{ height: CONTROL_HEIGHT }}
              value={category}
              onChange={event => { setCategory(event.target.value as DocumentCategory); setFormError(null); }}
            >
              <option value="">{t("Choose category")}</option>
              {CATEGORY_OPTIONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
            </select>
          </div>

          <div className="field-group">
            <label className="field-label">{t("Expiry date (if applicable)")}</label>
            <DateInput className="field-input" style={{ height: CONTROL_HEIGHT }} value={expiryDate} onChange={setExpiryDate} />
          </div>

          <DocumentFileField inputId="my-documents-file-input" label={t("Document file")} file={file} onChange={setFile} onProblem={setFormError} />
        </div>

        <div style={{ marginTop: 20, textAlign: "center" }}>
          <button className="btn btn-filled" onClick={handleSubmit} disabled={submitting}>
            {submitting ? t("Submitting…") : t("Submit for verification")}
          </button>
        </div>
      </div>
    </div>
  );
}
