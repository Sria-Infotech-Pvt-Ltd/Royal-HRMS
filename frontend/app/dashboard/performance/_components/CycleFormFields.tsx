"use client";

// The basics of a new review cycle: name, type, template, every deadline and the company-policy switches.

import MasterDataHint, { type MasterListState } from "@/components/masterData/MasterDataHint";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import type { CycleForm } from "@/lib/appraisalCycleForm";
import { CYCLE_TYPES } from "@/lib/performanceHub";
import type { ReviewTemplate } from "@/types/performanceHub";

interface Props {
  form: CycleForm;
  templates: ReviewTemplate[];
  templateList: MasterListState;
  onChange: (patch: Partial<CycleForm>) => void;
}

type DateKey = "period_start" | "period_end" | "self_review_due" | "manager_review_due" | "hr_calibration_due" | "publication_date";
type PolicyKey = "requires_final_approval" | "allow_qualitative_review" | "allow_disagreement";

function datePatch(key: DateKey, value: string): Partial<CycleForm> {
  const patch: Partial<CycleForm> = {};
  patch[key] = value;
  return patch;
}

function policyPatch(key: PolicyKey, value: boolean): Partial<CycleForm> {
  const patch: Partial<CycleForm> = {};
  patch[key] = value;
  return patch;
}

export default function CycleFormFields({ form, templates, templateList, onChange }: Props) {
  const t = useT();
  const dates: { key: DateKey; label: string }[] = [
    { key: "period_start", label: t("Period Start") },
    { key: "period_end", label: t("Period End") },
    { key: "self_review_due", label: t("Self-Review Due") },
    { key: "manager_review_due", label: t("Manager Review Due") },
    { key: "hr_calibration_due", label: t("HR calibration due (optional)") },
    { key: "publication_date", label: t("Publication date (optional)") },
  ];
  const policies: { key: PolicyKey; label: string; hint: string }[] = [
    { key: "requires_final_approval", label: t("Needs final management approval"), hint: t("Off: HR calibration makes the appraisal ready to publish.") },
    { key: "allow_qualitative_review", label: t("Allow appraisal without goals"), hint: t("For roles the policy appraises on the overall rating alone.") },
    { key: "allow_disagreement", label: t("Employees may record disagreement"), hint: t("When acknowledging the published outcome.") },
  ];
  const typeValue = (value: string) => CYCLE_TYPES.find(item => item.value === value)?.value ?? "annual";
  return (
    <>
      <div className="form-row cols-2">
        <div className="field-group mb-16">
          <label className="field-label" htmlFor="cycleName">{t("Name")}</label>
          <input id="cycleName" className="field-input" value={form.name} maxLength={100} onChange={event => onChange({ name: event.target.value })} placeholder={t("e.g. Annual appraisal 2026-27")} />
        </div>
        <div className="field-group mb-16">
          <label className="field-label" htmlFor="cycleType">{t("Cycle type")}</label>
          <select id="cycleType" className="field-input field-select" value={form.cycle_type} onChange={event => onChange({ cycle_type: typeValue(event.target.value) })}>
            {CYCLE_TYPES.map(item => <option key={item.value} value={item.value}>{t(item.label)}</option>)}
          </select>
        </div>
      </div>
      <div className="field-group mb-16">
        <label className="field-label" htmlFor="cycleTemplate">{t("Appraisal template")}</label>
        <select id="cycleTemplate" className="field-input field-select" value={form.template} onChange={event => onChange({ template: event.target.value })}>
          <option value="">{t("Match each employee to a template (department, designation, type)")}</option>
          {templates.map(template => <option key={template.id} value={template.id}>{template.name}</option>)}
        </select>
        <MasterDataHint kind="appraisalTemplate" count={templates.length} list={templateList} />
      </div>
      <div className="form-row cols-2">
        {dates.map(item => (
          <div key={item.key} className="field-group mb-16">
            <label className="field-label">{item.label}</label>
            <DateInput className="field-input" value={form[item.key]} onChange={isoDate => onChange(datePatch(item.key, isoDate))} />
          </div>
        ))}
      </div>
      <fieldset className="perf-fieldset">
        <legend className="field-label">{t("Company policy")}</legend>
        {policies.map(item => (
          <label key={item.key} className="perf-check">
            <input type="checkbox" checked={form[item.key]} onChange={event => onChange(policyPatch(item.key, event.target.checked))} />
            <span><strong>{item.label}</strong><small className="perf-muted">{item.hint}</small></span>
          </label>
        ))}
      </fieldset>
    </>
  );
}
