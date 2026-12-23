"use client";

// One group of rules with its own Save button. Nothing is sent until the confirmation lists the changes and it is confirmed.
import type { ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import type { SmartGeoRule, SmartGeoRuleDraft } from "@/types/smartGeoRules";
import RuleRow from "./RuleRow";

interface RuleGroupCardProps {
  group: string;
  rules: SmartGeoRule[];
  drafts: Record<string, SmartGeoRuleDraft>;
  pendingCount: number;
  isBusy: boolean;
  problem: string | null;
  notice?: ReactNode;
  onEdit: (rule: SmartGeoRule, next: SmartGeoRuleDraft) => void;
  onSave: () => void;
}

export default function RuleGroupCard({ group, rules, drafts, pendingCount, isBusy, problem, notice, onEdit, onSave }: RuleGroupCardProps) {
  const t = useT();
  return (
    <section className="card" style={{ marginBottom: 16 }} aria-label={group}>
      <div className="card-header"><h2 className="card-title">{group}</h2></div>
      <div className="card-body">
        {notice}
        {rules.map(rule => <RuleRow key={rule.name} rule={rule} draft={drafts[rule.name]} isDisabled={isBusy} onEdit={onEdit} />)}
        {problem && <div className="alert alert-warn" role="alert" style={{ marginTop: 12 }}><i className="ti ti-alert-triangle" /><span>{problem}</span></div>}
        <div style={{ marginTop: 12 }}>
          <button className="btn btn-filled" disabled={isBusy || pendingCount === 0} onClick={onSave}>{t("Save changes")}</button>
        </div>
      </div>
    </section>
  );
}
