"use client";

// "Correct name" next to an employee's name. After hiring the name is fixed; a mistake is corrected here, by an authorised person and
// with a reason, which goes into the audit trail. Used by the employee panel and by Edit full record.

import { useState } from "react";
import RefModal from "@/components/employees/RefModal";
import FieldError from "@/components/shared/FieldError";
import { useToast } from "@/components/ToastProvider";
import { useMayCorrectName } from "@/hooks/useMayCorrectName";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import clientApi from "@/lib/clientApi";

interface NameParts { first_name: string; middle_name: string; last_name: string }

interface Props {
  employeeCode: string;
  name: NameParts;
  /** The name was corrected: read the record again. */
  onCorrected: () => void;
}

export default function CorrectNameButton({ employeeCode, name, onCorrected }: Props) {
  const t = useT();
  const mayCorrect = useMayCorrectName();
  const [isOpen, setIsOpen] = useState(false);
  if (!mayCorrect || !employeeCode) return null;
  return (
    <>
      <button type="button" className="btn btn-ghost btn-sm" style={{ padding: "2px 8px", textTransform: "none", letterSpacing: 0 }} onClick={() => setIsOpen(true)}>
        <i className="ti ti-edit" aria-hidden="true" /> {t("Correct name")}
      </button>
      {isOpen && <NameCorrectionDialog employeeCode={employeeCode} name={name} onClose={() => setIsOpen(false)} onCorrected={() => { setIsOpen(false); onCorrected(); }} />}
    </>
  );
}

function NameCorrectionDialog({ employeeCode, name, onClose, onCorrected }: Props & { onClose: () => void }) {
  const t = useT();
  const { showToast } = useToast();
  const [form, setForm] = useState({ ...name, reason: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [isSaving, setIsSaving] = useState(false);

  async function save() {
    setErrors({});
    setProblem("");
    if (!form.reason.trim()) { setErrors({ reason: t("Enter the reason for this change.") }); return; }
    setIsSaving(true);
    try {
      await clientApi.post(API.employees.nameCorrection(employeeCode), form);
      showToast(t("Name corrected."), "success");
      onCorrected();
    } catch (err: unknown) {
      const { message, fieldErrors } = parseApiError(err, t("Something went wrong. Please try again."));
      setErrors(fieldErrors);
      if (Object.keys(fieldErrors).length === 0) setProblem(message);
      setIsSaving(false);
    }
  }

  const textField = (key: keyof NameParts, label: string, isRequired: boolean) => (
    <div className="f">
      <label htmlFor={`correct-${key}`}>{label} {isRequired ? <span className="req">*</span> : <span className="tag">{t("OPTIONAL")}</span>}</label>
      <input id={`correct-${key}`} className="finput" maxLength={100} value={form[key]} onChange={event => setForm(held => ({ ...held, [key]: event.target.value }))} />
      <FieldError message={errors[key]} />
    </div>
  );
  return (
    <RefModal
      title={t("Correct")} accent={t("name")} subtitle={t("The old name, the new name and the reason are recorded in the audit trail.")}
      onClose={onClose} closeDisabled={isSaving}
      actions={
        <>
          <button type="button" className="rvbtn ghost" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button type="button" className="rvbtn pri" onClick={save} disabled={isSaving}>{isSaving ? t("Saving…") : t("Correct name")}</button>
        </>
      }
    >
      {problem && <div className="alert alert-error" role="alert">{problem}</div>}
      <div className="g3">
        {textField("first_name", t("First name"), true)}
        {textField("middle_name", t("Middle name"), false)}
        {textField("last_name", t("Last name"), true)}
      </div>
      <div className="f">
        <label htmlFor="correct-reason">{t("Reason")} <span className="req">*</span></label>
        <textarea id="correct-reason" className="finput" rows={3} maxLength={300} value={form.reason} placeholder={t("For example: spelling as on the passport")}
          onChange={event => setForm(held => ({ ...held, reason: event.target.value }))} />
        <FieldError message={errors.reason} />
      </div>
    </RefModal>
  );
}
