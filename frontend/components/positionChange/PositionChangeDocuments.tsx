"use client";

// Supporting documents of the request form (optional): PDF, JPG or PNG, 5 MB each, at most five. A picked file waits here until the
// draft is saved or the request is submitted; files already on the draft can be removed again.

import { useRef, useState } from "react";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeForm } from "@/hooks/usePositionChangeForm";
import { ACCEPTED_EXTENSIONS, formatFileSize, validateDocumentFile } from "@/lib/documentFile";
import { MAX_DOCUMENTS } from "@/lib/positionChange";

export default function PositionChangeDocuments({ form }: { form: PositionChangeForm }) {
  const t = useT();
  const picker = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState("");
  const { documents, waitingFiles, busy } = form;
  const isFull = documents.length + waitingFiles.length >= MAX_DOCUMENTS;

  function onPicked(list: FileList | null) {
    const picked = Array.from(list ?? []);
    if (picker.current) picker.current.value = "";   // so the same file can be picked again after it was removed
    const refused = picked.map(validateDocumentFile).find(message => message !== null);
    if (refused) { setProblem(refused); return; }
    if (documents.length + waitingFiles.length + picked.length > MAX_DOCUMENTS) { setProblem(t("At most {count} files can be attached.", { count: MAX_DOCUMENTS })); return; }
    setProblem("");
    form.addFiles(picked);
  }

  return (
    <div className="f">
      <label>{t("Supporting documents")} <span className="tag">{t("OPTIONAL")}</span></label>
      {(documents.length > 0 || waitingFiles.length > 0) && (
        <ul className="pcr-files">
          {documents.map(document => (
            <FileLine key={document.id} name={document.file_name} size={document.file_size} disabled={busy !== null}
              onRemove={() => form.removeDocument(document, t("The file could not be removed."))} />
          ))}
          {waitingFiles.map(file => (
            <FileLine key={`${file.name}-${file.lastModified}-${file.size}`} name={file.name} size={file.size} disabled={busy !== null} onRemove={() => form.removeWaitingFile(file)} />
          ))}
        </ul>
      )}
      <div>
        <button type="button" className="rvbtn" disabled={isFull || busy !== null} onClick={() => picker.current?.click()}>
          <i className="ti ti-paperclip" aria-hidden /> {t("Attach files")}
        </button>
        <input ref={picker} type="file" hidden multiple accept={ACCEPTED_EXTENSIONS.join(",")} aria-label={t("Attach files")} onChange={event => onPicked(event.target.files)} />
      </div>
      <FieldError message={problem || form.fieldErrors.file} />
      <div className="hint">{t("PDF, JPG or PNG, up to 5 MB each, at most {count} files.", { count: MAX_DOCUMENTS })}</div>
    </div>
  );
}

function FileLine({ name, size, disabled, onRemove }: { name: string; size: number; disabled: boolean; onRemove: () => void }) {
  const t = useT();
  return (
    <li>
      <i className="ti ti-file" aria-hidden />
      <span>{name}</span>
      <small>{formatFileSize(size)}</small>
      <button type="button" className="rvbtn ghost" disabled={disabled} onClick={onRemove} aria-label={t("Remove {name}", { name })}><i className="ti ti-x" aria-hidden /></button>
    </li>
  );
}
