"use client";

// A password input with a show/hide toggle, in the directory dialogs' field style (`.f` / `.finput`).

import { useState } from "react";
import { useT } from "@/hooks/useI18n";

interface Props {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  required?: boolean;
  autoComplete?: "current-password" | "new-password";
}

export default function PasswordField({ id, label, value, onChange, disabled = false, required = false, autoComplete = "new-password" }: Props) {
  const t = useT();
  const [isVisible, setIsVisible] = useState(false);
  return (
    <div className="f">
      <label htmlFor={id}>{label}{required && <> <span className="req">*</span></>}</label>
      <div style={{ position: "relative" }}>
        <input
          id={id} className="finput" type={isVisible ? "text" : "password"} value={value} disabled={disabled}
          autoComplete={autoComplete} onChange={event => onChange(event.target.value)} style={{ paddingRight: 40 }}
        />
        <button
          type="button" onClick={() => setIsVisible(visible => !visible)} disabled={disabled}
          aria-label={isVisible ? t("Hide password") : t("Show password")} aria-pressed={isVisible}
          style={{ position: "absolute", right: 8, top: "50%", transform: "translateY(-50%)", background: "none", border: 0, cursor: "pointer", color: "var(--muted)" }}
        >
          <i className={`ti ${isVisible ? "ti-eye-off" : "ti-eye"}`} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
