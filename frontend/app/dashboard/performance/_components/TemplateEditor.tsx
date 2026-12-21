"use client";

// Create or edit an appraisal template: which rating scale it uses, the weightage of the Goals (KRA / KPI) section and
// the Overall rating section (they must total 100%), whether goals are required, and which departments, designations and
// employee types it is matched to. The other (unweighted) sections of an existing template are kept as they are.

import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";
import { toggled } from "@/lib/appraisalCycleForm";
import type { RatingScale, ReviewTemplate, TemplateSection } from "@/types/performanceHub";

interface TemplateForm {
  code: string; name: string; rating_scale: string; is_active: boolean; requires_goals: boolean;
  goals_weight: string; overall_weight: string; departments: string; designations: string; employee_types: string[];
}

interface Props {
  template: ReviewTemplate | null;
  scales: RatingScale[];
  isSaving: boolean;
  error: string;
  onClose: () => void;
  onSave: (body: object) => void;
}

const WEIGHTED = ["goals", "overall_rating"];
const weightOf = (sections: TemplateSection[], key: string) => String(sections.find(section => section.key === key)?.weight ?? 0);
const list = (value: string) => Array.from(new Set(value.split(",").map(item => item.trim()).filter(Boolean)));

function toForm(template: ReviewTemplate | null, scales: RatingScale[]): TemplateForm {
  const sections = template?.sections ?? [];
  return {
    code: template?.code ?? "", name: template?.name ?? "", rating_scale: template?.rating_scale ?? scales[0]?.id ?? "",
    is_active: template?.is_active ?? true, requires_goals: template?.requires_goals ?? true,
    goals_weight: template ? weightOf(sections, "goals") : "70", overall_weight: template ? weightOf(sections, "overall_rating") : "30",
    departments: (template?.departments ?? []).join(", "), designations: (template?.designations ?? []).join(", "), employee_types: template?.employee_types ?? [],
  };
}

function toBody(form: TemplateForm, template: ReviewTemplate | null): object {
  const others = (template?.sections ?? []).filter(section => !WEIGHTED.includes(section.key));
  const sections = [
    { key: "goals", label: "Goals (KRA / KPI)", weight: Number.parseInt(form.goals_weight, 10) || 0 },
    { key: "overall_rating", label: "Overall rating", weight: Number.parseInt(form.overall_weight, 10) || 0 },
    ...others,
  ];
  return {
    code: form.code.trim(), name: form.name.trim(), rating_scale: form.rating_scale || null, is_active: form.is_active,
    requires_goals: form.requires_goals, sections, departments: list(form.departments), designations: list(form.designations),
    employee_types: form.employee_types,
  };
}

export default function TemplateEditor({ template, scales, isSaving, error, onClose, onSave }: Props) {
  const t = useT();
  const [form, setForm] = useState<TemplateForm>(() => toForm(template, scales));
  const total = (Number.parseInt(form.goals_weight, 10) || 0) + (Number.parseInt(form.overall_weight, 10) || 0);
  const field = (key: "code" | "name" | "goals_weight" | "overall_weight" | "departments" | "designations", label: string, numeric = false) => (
    <div className="field-group mb-16">
      <label className="field-label" htmlFor={`template-${key}`}>{label}</label>
      <input id={`template-${key}`} className="field-input" inputMode={numeric ? "numeric" : undefined} value={form[key]} maxLength={numeric ? 3 : 500}
        onChange={event => setForm({ ...form, [key]: numeric ? event.target.value.replace(/\D/g, "") : event.target.value })} />
    </div>
  );

  return (
    <Modal
      title={<h2 className="modal-title">{template ? t("Edit appraisal template") : t("New appraisal template")}</h2>}
      onClose={onClose} size="lg" closeDisabled={isSaving} scrollBody
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={() => onSave(toBody(form, template))} disabled={isSaving || !form.code.trim() || !form.name.trim() || total !== 100}>{isSaving ? t("Saving…") : t("Save")}</button>
        </>
      }
    >
      {error && <div className="alert alert-error mb-16" role="alert">{error}</div>}
      <div className="form-row cols-2">{field("code", t("Code"))}{field("name", t("Name"))}</div>
      <div className="field-group mb-16">
        <label className="field-label" htmlFor="templateScale">{t("Rating scale")}</label>
        <select id="templateScale" className="field-input field-select" value={form.rating_scale} onChange={event => setForm({ ...form, rating_scale: event.target.value })}>
          {scales.map(scale => <option key={scale.id} value={scale.id}>{scale.name}</option>)}
        </select>
      </div>
      <div className="form-row cols-2">{field("goals_weight", t("Goals (KRA / KPI) weightage %"), true)}{field("overall_weight", t("Overall rating weightage %"), true)}</div>
      <p className={total === 100 ? "perf-muted" : "perf-weight-off"}>{t("Total weightage: {total}% (must be 100%)", { total })}</p>
      <label className="perf-check-inline"><input type="checkbox" checked={form.requires_goals} onChange={event => setForm({ ...form, requires_goals: event.target.checked })} /> {t("Goals must be assigned before the self-review can be submitted")}</label>
      <fieldset className="perf-fieldset">
        <legend className="field-label">{t("Applies to (leave empty for everyone)")}</legend>
        <div className="form-row cols-2">{field("departments", t("Departments (separate with commas)"))}{field("designations", t("Designations (separate with commas)"))}</div>
        <div className="perf-checks">
          {EMPLOYMENT_TYPES.map(type => (
            <label key={type} className="perf-check-inline"><input type="checkbox" checked={form.employee_types.includes(type)} onChange={() => setForm({ ...form, employee_types: toggled(form.employee_types, type) })} /> {t(type)}</label>
          ))}
        </div>
      </fieldset>
      <label className="perf-check-inline"><input type="checkbox" checked={form.is_active} onChange={event => setForm({ ...form, is_active: event.target.checked })} /> {t("Active")}</label>
    </Modal>
  );
}
