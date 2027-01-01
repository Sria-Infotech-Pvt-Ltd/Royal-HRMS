"use client";

// ── "Edit full record" ────────────────────────────────────────────────────
// The hire wizard's steps for somebody who already works here, in any order. What it holds and sends is in editRecordForm.ts, the order
// of saving in editRecordSave.ts, loading in hooks/useEditRecordForm.ts.
//
// Save closes the screen only when everything was stored. If anything is refused, the screen stays open with everything that was typed,
// shows the reason and opens the step it is about. The Employee ID, the joining date, the name, the employment type, the Company Code and
// the position are shown but never sent: after hiring they are fixed, or change only in their own forms.

import { useEffect, useRef, useState } from "react";
import EditRecordUnsavedChangesDialog from "./EditRecordUnsavedChangesDialog";
import Modal from "@/components/Modal";
import { DocumentReaderWindow } from "@/components/documents/RecordDocumentReader";
import { useToast } from "@/components/ToastProvider";
import { useEditRecordDocuments } from "@/hooks/useEditRecordDocuments";
import { useEditRecordDraft } from "@/hooks/useEditRecordDraft";
import { useEditRecordForm } from "@/hooks/useEditRecordForm";
import { useEditRecordSave } from "@/hooks/useEditRecordSave";
import { useEditRecordUploads } from "@/hooks/useEditRecordUploads";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { fullName, type Employee } from "../_data";
import EditRecordBody from "./EditRecordBody";
import { buildContactChanges } from "./editRecordContact";
import { formFromDraft } from "./editRecordDraft";
import { isSame } from "./editRecordForm";
import { NO_STEP } from "./editRecordSave";

interface EditRecordModalProps {
  employee: Employee;
  onClose: () => void;
  /** Called after a save or a saved draft, so the list and the panel behind refresh. */
  onChanged?: () => void;
}

/** The page behind must not scroll while this tall screen is open. */
function useLockedPageScroll() {
  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);
}

/** The browser asks before the tab is closed while something is unsaved. */
function useUnsavedWarning(hasUnsaved: boolean) {
  useEffect(() => {
    if (!hasUnsaved) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [hasUnsaved]);
}

export default function EditRecordModal({ employee, onClose, onChanged }: EditRecordModalProps) {
  const t = useT();
  const { showToast } = useToast();
  useLockedPageScroll();
  const editor = useEditRecordForm(employee.id);
  const { form, baseline } = editor;
  const draft = useEditRecordDraft(employee.id);
  const { recordDocuments, hasFilledIn } = useEditRecordDocuments(employee.id, editor.takeReadDetails);
  const uploads = useEditRecordUploads(employee.id, employee.photoUrl, editor.refreshDocuments, recordDocuments.offer);
  const { isSaving, save } = useEditRecordSave(employee.id, editor.record?.uuid ?? "");
  const canEditContact = usePermission("employees.edit");

  const [step, setStep] = useState(0);
  const [isLoginChangeConfirmed, setIsLoginChangeConfirmed] = useState(false);
  const [problem, setProblem] = useState<{ message: string; fieldErrors: Record<string, string> } | null>(null);
  const [isAskingToClose, setIsAskingToClose] = useState(false);
  /** What was last kept as a draft: closing right after that loses nothing, so it is not asked about. */
  const keptAsDraft = useRef<string | null>(null);

  const hasChanges = form !== null && baseline !== null && !isSame(form, baseline);
  useUnsavedWarning(hasChanges);
  const isBusy = isSaving || draft.isSavingDraft;

  function closeAndRefresh() {
    if (uploads.hasUploaded || hasFilledIn) onChanged?.();
    onClose();
  }

  function requestClose() {
    if (hasChanges && JSON.stringify(form) !== keptAsDraft.current) setIsAskingToClose(true);
    else closeAndRefresh();
  }

  async function saveRecord() {
    if (!form || !baseline || isBusy) return;
    if (!hasChanges) {
      if (!uploads.hasUploaded && !hasFilledIn) showToast(t("Nothing was changed, so there was nothing to save."), "info");
      else showToast(t("Employee details updated successfully."), "success");
      closeAndRefresh();
      return;
    }
    setProblem(null);
    const contactChanges = buildContactChanges(form.personal, baseline.personal, canEditContact, isLoginChangeConfirmed);
    const result = await save({ before: baseline, now: form }, contactChanges, recordDocuments.reasonsFor);
    if (!result.isSaved) {
      editor.setBaseline(result.before);
      editor.setForm(result.now);
      setProblem({ message: result.message, fieldErrors: result.fieldErrors });
      if (result.step !== NO_STEP) setStep(result.step);
      return;
    }
    await draft.removeDraft();   // the changes are on the record now: a draft of them is out of date
    showToast(t("Employee details updated successfully."), "success");
    onChanged?.();
    onClose();
  }

  async function keepDraft(shouldClose: boolean) {
    if (!form) return;
    if (!(await draft.saveDraft(form, step))) { showToast(t("Failed to save draft. Please try again."), "error"); return; }
    showToast(t("Draft saved."), "success");
    keptAsDraft.current = JSON.stringify(form);
    onChanged?.();
    if (shouldClose) onClose();
  }

  async function resumeDraft() {
    const stored = await draft.resumeDraft();
    if (!stored || !baseline) { showToast(t("Failed to resume the draft."), "error"); return; }
    editor.setForm(formFromDraft(baseline, stored.data));
    setStep(stored.step);
  }

  return (
    <>
      <Modal
        title={<EditRecordTitle name={fullName(employee)} code={employee.code} />}
        onClose={requestClose} closeDisabled={isSaving} size="lg" maxWidth={1100} scrollBody
        bodyStyle={{ padding: 0, overflow: "hidden", display: "flex", flexDirection: "column" }}
        footer={
          <div className="flex items-center gap-3 w-full justify-end">
            {problem && <span role="alert" className="field-error-msg" style={{ marginRight: "auto" }}>{problem.message}</span>}
            <button type="button" onClick={() => keepDraft(false)} disabled={isBusy || !form} className="btn btn-ghost">
              {draft.isSavingDraft ? t("Saving…") : t("Save as draft")}
            </button>
            <button type="button" onClick={saveRecord} disabled={isBusy || !form} className="btn btn-filled">
              {isSaving ? <><i className="ti ti-loader-2 animate-spin" aria-hidden="true" /> {t("Saving…")}</> : t("Save")}
            </button>
          </div>
        }
      >
        <EditRecordBody
          employee={employee} editor={editor} uploads={uploads} recordDocuments={recordDocuments} step={step} onStepChange={setStep}
          offeredDraft={draft.offered} onResumeDraft={resumeDraft} onDiscardDraft={draft.removeDraft}
          contact={{ canEdit: canEditContact, isLoginChangeConfirmed, onLoginChangeConfirmed: setIsLoginChangeConfirmed }}
          problem={problem} onTyped={() => setProblem(null)}
          onChangedElsewhere={() => { void editor.refreshRecord(); onChanged?.(); }}
        />
      </Modal>
      <DocumentReaderWindow documents={recordDocuments} />

      {isAskingToClose && (
        <EditRecordUnsavedChangesDialog
          saving={isSaving} savingDraft={draft.isSavingDraft}
          onKeepEditing={() => setIsAskingToClose(false)}
          onDontSave={() => { setIsAskingToClose(false); closeAndRefresh(); }}
          onSaveAsDraft={async () => { setIsAskingToClose(false); await keepDraft(true); }}
          onSave={async () => { setIsAskingToClose(false); await saveRecord(); }}
        />
      )}
    </>
  );
}

function EditRecordTitle({ name, code }: { name: string; code: string }) {
  const t = useT();
  return (
    <div>
      <div className="text-[18px] font-bold">{t("Edit")} <span style={{ color: "var(--primary)", fontStyle: "italic" }}>{t("record")}</span> <span style={{ fontWeight: 500, fontSize: 13, color: "var(--on-variant)" }}>{name} · {code}</span></div>
      <div className="text-[12px] mt-0.5" style={{ color: "var(--on-variant)", fontWeight: 400 }}>
        {t("Jump to any section, change what you need, and save. Nothing else has to be re-entered.")}
      </div>
    </div>
  );
}
