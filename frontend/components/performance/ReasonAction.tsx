"use client";

// A step that needs (or may take) a written reason: return to the employee, the manager or HR, cancel, approve with
// remarks. The button opens a small form in place; the reason is required unless `isRequired` is false.

import { useId, useState } from "react";
import { useT } from "@/hooks/useI18n";

interface Props {
  label: string;
  icon: string;
  prompt: string;
  confirmLabel: string;
  isBusy: boolean;
  isRequired?: boolean;
  tone?: "filled" | "outline" | "danger";
  /** Resolves true when the server accepted the step; the form then closes. */
  onSubmit: (text: string) => Promise<boolean>;
}

const BUTTON = { filled: "btn btn-filled", outline: "btn btn-outline", danger: "btn btn-danger" } as const;

export default function ReasonAction({ label, icon, prompt, confirmLabel, isBusy, isRequired = true, tone = "outline", onSubmit }: Props) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const [text, setText] = useState("");
  const fieldId = useId();

  if (!isOpen) {
    return <button type="button" className={BUTTON[tone]} onClick={() => setIsOpen(true)} disabled={isBusy}><i className={`ti ${icon}`} /> {label}</button>;
  }
  const submit = async () => {
    if (await onSubmit(text.trim())) { setIsOpen(false); setText(""); }
  };
  return (
    <div className="perf-reason">
      <label className="field-label" htmlFor={fieldId}>{prompt}</label>
      <textarea id={fieldId} className="field-input" rows={3} value={text} maxLength={2000} onChange={event => setText(event.target.value)} />
      <div className="appraisal-actions">
        <button type="button" className="btn btn-ghost" onClick={() => setIsOpen(false)} disabled={isBusy}>{t("Cancel")}</button>
        <button type="button" className={tone === "danger" ? BUTTON.danger : BUTTON.filled} onClick={submit} disabled={isBusy || (isRequired && !text.trim())}>
          {isBusy ? t("Working…") : confirmLabel}
        </button>
      </div>
    </div>
  );
}
