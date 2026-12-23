"use client";

// One rule: its label, the editor, the default, an "Edited" marker (a value is saved, or a change is waiting to be saved) and Reset to default.
import { useT } from "@/hooks/useI18n";
import { currentEditorValue, displayValue, isRealChange } from "@/lib/smartGeoRules";
import type { SmartGeoRule, SmartGeoRuleDraft } from "@/types/smartGeoRules";
import RuleEditor from "./RuleEditor";

interface RuleRowProps {
  rule: SmartGeoRule;
  draft: SmartGeoRuleDraft | undefined;
  isDisabled: boolean;
  onEdit: (rule: SmartGeoRule, next: SmartGeoRuleDraft) => void;
}

export default function RuleRow({ rule, draft, isDisabled, onEdit }: RuleRowProps) {
  const t = useT();
  const words = { on: t("Switched on"), off: t("Switched off"), empty: t("Empty") };
  const hasPendingChange = isRealChange(rule, draft);
  const isEdited = rule.isChanged || hasPendingChange;
  const canReset = rule.isChanged && draft !== null;

  return (
    <div style={{ padding: "12px 0", borderBottom: "1px solid var(--outline-v)" }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", marginBottom: 6 }}>
        <label htmlFor={`smart-geo-rule-${rule.name}`} style={{ fontSize: 13.5, fontWeight: 600, color: "var(--on-bg)" }}>{rule.label}</label>
        {isEdited && <span className="chip" data-testid={`edited-${rule.name}`}>{t("Edited")}</span>}
        {draft === null && rule.isChanged && <span style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("Will go back to the default")}</span>}
      </div>
      <RuleEditor rule={rule} value={currentEditorValue(rule, draft)} isDisabled={isDisabled} onChange={next => onEdit(rule, next)} />
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", marginTop: 6, fontSize: 12, color: "var(--on-variant)" }}>
        <span>{t("Default: {value}", { value: displayValue(rule, rule.default, words) })}</span>
        {rule.min !== null && rule.max !== null && rule.kind === "int" && <span>{rule.min}–{rule.max}</span>}
        {canReset && <button type="button" className="btn btn-ghost" disabled={isDisabled} onClick={() => onEdit(rule, null)}>{t("Reset to default")}</button>}
      </div>
    </div>
  );
}
