"use client";

// A formula or condition box that checks itself as you type: green when it reads correctly and only uses known names,
// red with the reason otherwise. `known` is what this formula may use (earlier components); the base values every slip
// provides (base, variable, payment_days ...) are always allowed by the server.

import { useFormulaCheck } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import styles from "./setup.module.css";

interface FormulaFieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  known: string[];
  placeholder?: string;
  disabled?: boolean;
  hint?: string;
  /** Keep the label for screen readers only (inside a table row whose column header already says what it is). */
  hideLabel?: boolean;
}

export default function FormulaField({ id, label, value, onChange, known, placeholder, disabled, hint, hideLabel }: FormulaFieldProps) {
  const t = useT();
  const check = useFormulaCheck(disabled ? "" : value, known);
  return (
    <div className="f">
      <label htmlFor={id} className={hideLabel ? "sr-only" : undefined}>{label}</label>
      <textarea
        id={id} className={styles.formula} value={value} placeholder={placeholder} disabled={disabled} spellCheck={false}
        onChange={event => onChange(event.target.value)} rows={2}
      />
      {check && (
        <span className={`${styles.check} ${check.is_valid ? styles.ok : styles.bad}`} role="status">
          <i className={`ti ${check.is_valid ? "ti-circle-check" : "ti-alert-circle"}`} />
          {check.is_valid ? t("Looks right.") : check.problem}
        </span>
      )}
      {hint && <span className="hint">{hint}</span>}
    </div>
  );
}
