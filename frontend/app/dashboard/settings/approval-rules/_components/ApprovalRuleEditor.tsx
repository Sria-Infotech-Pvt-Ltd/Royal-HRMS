"use client";

// The editor that opens inside a workflow's row (no pop-up). The flow at the top changes live as the two approvers are picked, so what is
// about to be saved is visible first. Level 1 is required; level 2 is optional. "Apply to all" sends the same approvers to every workflow.

import { useT } from "@/hooks/useI18n";
import SearchableSelect from "@/components/SearchableSelect";
import { buildApproverOptions, fromSelectValue } from "@/lib/approvalRuleOptions";
import type { EditState } from "@/hooks/useApprovalRules";
import ApprovalFlow from "./ApprovalFlow";
import { BRAND, flowSteps, tint } from "./approvalFlowView";

interface Props {
  editing: EditState;
  workflowCount: number;
  applyAll: boolean;
  saving: boolean;
  apiError: string;
  onApplyAll: (value: boolean) => void;
  onChoice: (level: "l1_choice" | "l2_choice", value: string) => void;
  onSave: () => void;
  onClose: () => void;
}

export default function ApprovalRuleEditor({ editing, workflowCount, applyAll, saving, apiError, onApplyAll, onChoice, onSave, onClose }: Props) {
  const t = useT();
  const l1Options = buildApproverOptions(editing.eligible, editing.l1_saved);
  const l2Options = buildApproverOptions(editing.eligible, editing.l2_saved);
  const labelOf = (options: { value: string; label: string }[], value: string) => options.find(option => option.value === value)?.label ?? "";
  // The photo of a chosen person comes from the list of people the dropdown offers.
  const photoOf = (choice: string) => editing.eligible.find(person => person.id === fromSelectValue(choice).userId)?.profile_photo_url;
  const steps = flowSteps(
    { kind: fromSelectValue(editing.l1_choice).kind, label: labelOf(l1Options, editing.l1_choice), photoUrl: photoOf(editing.l1_choice) },
    { kind: fromSelectValue(editing.l2_choice).kind, label: labelOf(l2Options, editing.l2_choice), photoUrl: photoOf(editing.l2_choice) },
  );

  return (
    <section aria-label={t("Edit {label}", { label: editing.workflow_label })} className="ar-editor" style={{ margin: "0 20px 18px", padding: "16px 18px", borderRadius: 16, background: tint(BRAND, 0.04), border: `1px solid ${tint(BRAND, 0.2)}` }}>
      {apiError && <div role="alert" className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {apiError}</div>}

      <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: ".06em", textTransform: "uppercase", color: "var(--on-variant)", marginBottom: 10 }}>{t("How a request will flow")}</div>
      <div style={{ marginBottom: 16 }}><ApprovalFlow steps={steps} /></div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 16, marginBottom: 14 }}>
        <div className="field-group" style={{ margin: 0 }}>
          <label className="field-label">{t("L1 approver *")}</label>
          <SearchableSelect value={editing.l1_choice} onChange={value => onChoice("l1_choice", value)} placeholder={t("— Select who approves —")} options={l1Options} inputClassName="field-input" />
          {!editing.l1_choice && <p className="field-error-msg">{t("Pick who approves first. Level 1 is required.")}</p>}
        </div>
        <div className="field-group" style={{ margin: 0 }}>
          <label className="field-label">{t("L2 approver")} <span style={{ color: "var(--on-variant)", fontWeight: 400 }}>{t("(leave blank for single-level)")}</span></label>
          <SearchableSelect value={editing.l2_choice} onChange={value => onChoice("l2_choice", value)} placeholder={t("— Single level (no L2) —")} options={l2Options} inputClassName="field-input" />
          {editing.l2_choice && <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 6 }} onClick={() => onChoice("l2_choice", "")}><i className="ti ti-x" /> {t("Remove level 2")}</button>}
        </div>
      </div>

      <p className="hint" style={{ margin: "0 0 14px" }}>{t("Reporting manager: an employee's dotted-line manager decides first when one is set. Next manager above: the next filled level of the organisation chart.")}</p>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
        {workflowCount > 1
          ? <label className="module-check"><input type="checkbox" checked={applyAll} onChange={event => onApplyAll(event.target.checked)} /><span>{t("Apply these approvers to all {count} workflows", { count: workflowCount })}</span></label>
          : <span />}
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn btn-ghost" onClick={onClose} disabled={saving}>{t("Cancel")}</button>
          <button className="btn btn-filled" onClick={onSave} disabled={saving || !editing.l1_choice}>
            {saving ? <><i className="ti ti-loader-2 spin" /> {t("Saving…")}</> : applyAll ? t("Save to all") : t("Save Rule")}
          </button>
        </div>
      </div>
    </section>
  );
}
