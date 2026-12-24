"use client";

// Settings -> Smart Geo Rules: every rule, grouped (Push reminders first). Edit, then Save a group: a confirmation lists old -> new and
// only the changed rules are sent. The server checks permission and every value; its message is shown in the group it belongs to.
import { useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoRules } from "@/hooks/useSmartGeoRules";
import { buildChanges, currentEditorValue, displayValue, groupRules, isRealChange } from "@/lib/smartGeoRules";
import type { SmartGeoRule, SmartGeoRuleChange, SmartGeoRuleDraft, SmartGeoRuleGroup } from "@/types/smartGeoRules";
import PushStatusNote from "./PushStatusNote";
import RuleGroupCard from "./RuleGroupCard";
import RulesConfirmModal from "./RulesConfirmModal";

const REFUSED = 403;
const PUSH_GROUP = "Push reminders";

export default function SmartGeoRulesScreen() {
  const t = useT();
  const { showToast } = useToast();
  const { rules, loading, error, status, pushStatus, isSaving, save } = useSmartGeoRules();
  const [drafts, setDrafts] = useState<Record<string, SmartGeoRuleDraft>>({});
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState<SmartGeoRuleGroup | null>(null);
  const words = { on: t("Switched on"), off: t("Switched off"), empty: t("Empty") };

  if (status === REFUSED) {
    return <div className="alert alert-warn" role="alert"><i className="ti ti-lock" /><span>{t("You do not have access to Smart Geo rules. Ask an administrator to give your position the Smart Geo manager permission.")}</span></div>;
  }
  if (loading && rules.length === 0) return <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Loading…")}</p>;
  if (error && rules.length === 0) return <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the rules.")}</p>;

  function edit(rule: SmartGeoRule, next: SmartGeoRuleDraft) {
    setProblems(current => ({ ...current, [rule.group]: "" }));
    setDrafts(current => {
      const updated = { ...current, [rule.name]: next };
      if (!isRealChange(rule, next) && next !== null) delete updated[rule.name];
      return updated;
    });
  }
  function pendingRules(group: SmartGeoRuleGroup) { return group.rules.filter(rule => isRealChange(rule, drafts[rule.name])); }
  function describeChanges(group: SmartGeoRuleGroup): SmartGeoRuleChange[] {
    return pendingRules(group).map(rule => {
      const next = drafts[rule.name];
      const after = currentEditorValue(rule, next);
      return { rule, oldText: displayValue(rule, rule.value, words), newText: typeof after === "boolean" ? (after ? words.on : words.off) : displayValue(rule, after, words) };
    });
  }
  function ask(group: SmartGeoRuleGroup) {
    if (buildChanges(group.rules, drafts) === null) { setProblems(current => ({ ...current, [group.group]: t("Enter a whole number.") })); return; }
    setConfirming(group);
  }
  async function confirm() {
    if (!confirming) return;
    const changes = buildChanges(confirming.rules, drafts);
    if (!changes) return;
    const result = await save(changes);
    if (result.isSaved) {
      showToast(t("Settings saved."), "success");
      setDrafts(current => { const rest = { ...current }; for (const rule of confirming.rules) delete rest[rule.name]; return rest; });
      setProblems(current => ({ ...current, [confirming.group]: "" }));
    } else {
      const message = result.isRefused ? t("Only an all-branches Smart Geo manager can change these rules.") : result.message;
      setProblems(current => ({ ...current, [confirming.group]: message }));
    }
    setConfirming(null);
  }

  return (
    <>
      {groupRules(rules).map(group => (
        <RuleGroupCard
          key={group.group} group={group.group} rules={group.rules} drafts={drafts} pendingCount={pendingRules(group).length}
          isBusy={isSaving} problem={problems[group.group] || null} onEdit={edit} onSave={() => ask(group)}
          notice={group.group === PUSH_GROUP ? <PushStatusNote status={pushStatus} /> : undefined}
        />
      ))}
      {confirming && <RulesConfirmModal groupName={confirming.group} changes={describeChanges(confirming)} isBusy={isSaving} onConfirm={confirm} onClose={() => setConfirming(null)} />}
    </>
  );
}
