"use client";

// The field frame of the edit form: label, required mark, tag, input, then the message or the hint. One look for every step.

import type { ReactNode } from "react";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";

interface EditFieldProps {
  label: string;
  children: ReactNode;
  isRequired?: boolean;
  isOptional?: boolean;
  tag?: string;
  hint?: string;
  error?: string;
}

export function EditField({ label, children, isRequired, isOptional, tag, hint, error }: EditFieldProps) {
  const t = useT();
  return (
    <div className="f hw-field" data-hw-invalid={error ? "true" : undefined}>
      <label>{label} {isRequired && <span className="req">*</span>}{isOptional && <span className="tag">{t("OPTIONAL")}</span>}{tag && <span className="tag">{tag}</span>}</label>
      {children}
      <FieldError message={error} />
      {hint && !error && <div className="hint">{hint}</div>}
    </div>
  );
}

interface YesNoFieldProps { label: string; tag: string; hint: string; value: string; onChange: (value: string) => void }

export function YesNoField({ label, tag, hint, value, onChange }: YesNoFieldProps) {
  const t = useT();
  return (
    <EditField label={label} tag={tag} hint={hint}>
      <select className="finput" value={value} onChange={event => onChange(event.target.value)}>
        <option value="no">{t("No")}</option><option value="yes">{t("Yes")}</option>
      </select>
    </EditField>
  );
}
