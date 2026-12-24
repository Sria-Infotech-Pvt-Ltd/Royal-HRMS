"use client";

// The control for one rule, by kind: a switch, a number box with its range, a drop-down of the allowed choices, or a text box.
// A rule the screen cannot edit (the payroll-state list) is shown as read-only text.
import { useT } from "@/hooks/useI18n";
import type { SmartGeoRule } from "@/types/smartGeoRules";

interface RuleEditorProps {
  rule: SmartGeoRule;
  value: boolean | string;
  isDisabled: boolean;
  onChange: (next: boolean | string) => void;
}

export default function RuleEditor({ rule, value, isDisabled, onChange }: RuleEditorProps) {
  const t = useT();
  const id = `smart-geo-rule-${rule.name}`;

  if (rule.kind === "statuses") {
    return <span style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{String(value)} · {t("Cannot be edited here")}</span>;
  }
  if (typeof value === "boolean") {
    return (
      <button
        type="button" id={id} role="switch" aria-checked={value} aria-label={rule.label} disabled={isDisabled}
        className={`btn ${value ? "btn-filled" : "btn-ghost"}`} onClick={() => onChange(!value)}
      >
        {value ? t("Switched on") : t("Switched off")}
      </button>
    );
  }
  if (rule.kind === "choice") {
    return (
      <select id={id} className="field-input" aria-label={rule.label} value={value} disabled={isDisabled} onChange={event => onChange(event.target.value)}>
        {(rule.choices ?? []).map(choice => <option key={choice} value={choice}>{choice}</option>)}
      </select>
    );
  }
  if (rule.kind === "pem") {
    return <textarea id={id} className="field-input" rows={4} aria-label={rule.label} value={value} disabled={isDisabled} onChange={event => onChange(event.target.value)} />;
  }
  if (rule.kind === "int") {
    return (
      <input
        id={id} className="field-input" type="number" inputMode="numeric" step={1} min={rule.min ?? undefined} max={rule.max ?? undefined}
        aria-label={rule.label} value={value} disabled={isDisabled} onChange={event => onChange(event.target.value)}
      />
    );
  }
  return (
    <input
      id={id} className="field-input" type="text" aria-label={rule.label} value={value} disabled={isDisabled}
      minLength={rule.min ?? undefined} maxLength={rule.max ?? undefined} onChange={event => onChange(event.target.value)}
    />
  );
}
