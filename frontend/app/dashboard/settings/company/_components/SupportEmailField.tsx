"use client";

// One optional help-contact email in Company Info > Contact & branding (HR support, IT support). Both are shown on the public
// sign-in page, so the hint says so.

import { useT } from "@/hooks/useI18n";

interface SupportEmailFieldProps {
  id: string;
  label: string;
  value: string;
  error?: string;
  placeholder: string;
  help: string;
  disabled: boolean;
  onChange: (value: string) => void;
}

export default function SupportEmailField({ id, label, value, error, placeholder, help, disabled, onChange }: SupportEmailFieldProps) {
  const t = useT();
  const helpId = `${id}-help`;
  return (
    <div className="field-group">
      <label className="field-label" htmlFor={id}>{label} <span style={{ fontWeight: 400, color: "var(--on-variant)" }}>{t("(optional)")}</span></label>
      <input
        id={id} type="email" className={`field-input${error ? " field-error" : ""}`} value={value} disabled={disabled}
        placeholder={placeholder} aria-describedby={helpId} onChange={event => onChange(event.target.value)}
      />
      {error
        ? <div className="field-error-msg">{error}</div>
        : <div id={helpId} style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 6 }}>{help}</div>}
    </div>
  );
}
