"use client";

// The file box of a document form: choose, view before sending, change, remove. The picked file stays in the browser until the form is sent.

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useT } from "@/hooks/useI18n";
import { ACCEPTED_EXTENSIONS, ACCEPTED_TYPES_LABEL, MAX_FILE_SIZE_LABEL, formatFileSize, validateDocumentFile } from "@/lib/documentFile";

/** One height for every control of the form, so the select, date box and file box line up. */
export const CONTROL_HEIGHT = 40;

const ICON_BUTTON = {
  display: "inline-flex", alignItems: "center", justifyContent: "center", width: 26, height: 26,
  border: 0, borderRadius: 6, background: "none", color: "var(--on-variant)", cursor: "pointer", flexShrink: 0, textDecoration: "none",
} as const;
const ICON = { fontSize: 16, margin: 0, color: "inherit" } as const;

interface Props {
  /** Unique on the page: the visible box is a label of the hidden file input. */
  inputId: string;
  label: string;
  file: File | null;
  onChange: (file: File | null) => void;
  /** Why the picked file was refused, or null once a good one was picked. */
  onProblem: (problem: string | null) => void;
}

export default function DocumentFileField({ inputId, label, file, onChange, onProblem }: Props) {
  const t = useT();
  const inputRef = useRef<HTMLInputElement>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  // Build (and always release) the temporary URL behind "View". An emptied form also empties the browser's own file input.
  useEffect(() => {
    if (!file) {
      setPreviewUrl(null);
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function pick(event: ChangeEvent<HTMLInputElement>) {
    const picked = event.target.files?.[0];
    if (!picked) return;
    const problem = validateDocumentFile(picked);
    if (problem && inputRef.current) inputRef.current.value = "";
    onProblem(problem);
    onChange(problem ? null : picked);
  }

  return (
    <div className="field-group">
      <span className="field-label">{label}</span>
      <input ref={inputRef} id={inputId} type="file" accept={ACCEPTED_EXTENSIONS.join(",")} onChange={pick} style={{ display: "none" }} aria-label={label} />
      {file ? (
        <div className="field-input" style={{ height: CONTROL_HEIGHT, display: "flex", alignItems: "center", gap: 6, padding: "0 6px 0 12px" }}>
          <i className="ti ti-file" aria-hidden="true" style={{ ...ICON, color: "var(--primary)" }} />
          <span title={file.name} style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</span>
          <span style={{ fontSize: 11, color: "var(--on-variant)", flexShrink: 0 }}>{formatFileSize(file.size)}</span>
          {previewUrl && (
            <a href={previewUrl} target="_blank" rel="noopener noreferrer" title={t("View file")} aria-label={t("View file")} style={ICON_BUTTON}><i className="ti ti-eye" style={ICON} /></a>
          )}
          <label htmlFor={inputId} title={t("Change file")} aria-label={t("Change file")} style={ICON_BUTTON}><i className="ti ti-replace" style={ICON} /></label>
          <button type="button" onClick={() => onChange(null)} title={t("Remove file")} aria-label={t("Remove file")} style={ICON_BUTTON}><i className="ti ti-x" style={ICON} /></button>
        </div>
      ) : (
        <label htmlFor={inputId} className="field-input" style={{ height: CONTROL_HEIGHT, display: "flex", alignItems: "center", gap: 8, cursor: "pointer", color: "var(--on-variant)" }}>
          <i className="ti ti-paperclip" aria-hidden="true" style={ICON} />
          <span>{t("Choose file")}</span>
        </label>
      )}
      <div style={{ fontSize: 11.5, color: "var(--on-variant)", marginTop: 6 }}>{t("Accepted: {types} · Max {size}", { types: ACCEPTED_TYPES_LABEL, size: MAX_FILE_SIZE_LABEL })}</div>
    </div>
  );
}
