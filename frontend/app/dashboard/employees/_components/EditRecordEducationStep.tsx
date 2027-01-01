"use client";

// Edit record > Education & experience, with the skills and certifications already on the employee's record.

import EducationChecklist from "@/app/onboarding/_components/EducationChecklist";
import ExperienceList from "@/app/onboarding/_components/ExperienceList";
import type { HireDocument } from "@/components/DocUploadButton";
import SkillsSummary from "@/components/employees/SkillsSummary";
import { useT } from "@/hooks/useI18n";
import type { EducationExperienceFieldConfigResponse } from "@/types/onboardingFieldConfig";
import { EditField } from "./EditRecordFields";
import { nextTempId, type EditRecordForm } from "./editRecordForm";

interface Props {
  form: EditRecordForm;
  onChange: (change: (form: EditRecordForm) => EditRecordForm) => void;
  fieldConfig: EducationExperienceFieldConfigResponse;
  documents: HireDocument[];
  uploading: string | null;
  onUploadDoc: (documentType: string, file: File) => void;
  /** This person may not read the education and experience rows, so only the skills and certifications are shown. */
  isListHidden: boolean;
}

function SummaryStrip({ items }: { items: [string, string][] }) {
  const t = useT();
  return (
    <div className="flex flex-wrap gap-x-6 gap-y-2 rounded-lg px-3.5 py-2.5 mb-3" style={{ background: "var(--brand-tint)" }}>
      {items.map(([label, value]) => (
        <div key={label}>
          <div className="text-[9px] font-bold tracking-wider uppercase" style={{ color: "var(--primary)" }}>{t(label)}</div>
          <div className="text-[12.5px] font-semibold" style={{ color: "var(--on-bg)" }}>{value || "—"}</div>
        </div>
      ))}
    </div>
  );
}

function EducationAndExperience({ form, onChange, fieldConfig, documents, uploading, onUploadDoc }: Props) {
  const { educationEntries, experienceEntries } = form;
  const highest = educationEntries.find(entry => entry.is_highest);
  const latest = experienceEntries[0];
  const files = { documents, uploading, onUploadDoc, error: null };
  return (
    <>
      <SummaryStrip items={[
        ["Qualifications", String(educationEntries.length)], ["Highest", highest?.level ?? ""], ["Institution", highest?.institution ?? ""],
        ["Specialization", highest?.specialization ?? ""], ["Grade", highest?.percentage ?? ""], ["Completed", highest?.end_date ?? ""],
      ]} />
      <EducationChecklist
        {...files} entries={educationEntries} fieldConfig={fieldConfig.education}
        onAdd={() => onChange(held => ({ ...held, educationEntries: [...held.educationEntries, { id: nextTempId(), level: "", custom_level_label: "", institution: "", specialization: "", percentage: "", start_date: "", end_date: "", is_highest: false }] }))}
        onFieldChange={(id, field, value) => onChange(held => ({ ...held, educationEntries: held.educationEntries.map(entry => (entry.id === id ? { ...entry, [field]: value } : entry)) }))}
        onRemove={id => onChange(held => ({ ...held, educationEntries: held.educationEntries.filter(entry => entry.id !== id) }))}
        onSetHighest={id => onChange(held => ({ ...held, educationEntries: held.educationEntries.map(entry => ({ ...entry, is_highest: entry.id === id })) }))}
      />
      <div className="divider" />
      <SummaryStrip items={[
        ["Employers", String(experienceEntries.length)], ["Most recent", latest ? `${latest.designation} · ${latest.employer_name}` : ""], ["Last working day", latest?.end_date ?? ""],
      ]} />
      <ExperienceList
        {...files} totalExperienceYears={null} entries={experienceEntries} fieldConfig={fieldConfig.experience}
        onAdd={() => onChange(held => ({ ...held, experienceEntries: [...held.experienceEntries, { id: nextTempId(), employer_name: "", designation: "", employment_type: "full_time", start_date: "", end_date: "", is_current: false, responsibilities: "", reason_for_leaving: "" }] }))}
        onFieldChange={(id, field, value) => onChange(held => ({ ...held, experienceEntries: held.experienceEntries.map(entry => (entry.id === id ? { ...entry, [field]: value } : entry)) }))}
        onRemove={id => onChange(held => ({ ...held, experienceEntries: held.experienceEntries.filter(entry => entry.id !== id) }))}
      />
      <div className="divider" />
    </>
  );
}

export default function EditRecordEducationStep(props: Props) {
  const t = useT();
  const { form, onChange, isListHidden } = props;
  return (
    <div className="wiz-wide-add">
      {isListHidden
        ? <div className="alert alert-info">{t("Your role cannot see or change this section. Everything else can be edited.")}</div>
        : <EducationAndExperience {...props} />}
      <div className="sechead">{t("SKILLS & CERTIFICATIONS")}</div>
      <SkillsSummary
        primary={form.employment.primary_skills ?? []} secondary={form.employment.secondary_skills ?? []} earlierText={form.coreSkills}
        onSecondaryChange={skills => onChange(held => ({ ...held, employment: { ...held.employment, secondary_skills: skills } }))}
      />
      <div className="g3">
        <EditField label={t("Certifications")} isOptional>
          <input className="finput" value={form.certifications} placeholder={t("Certification and year")}
            onChange={event => onChange(held => ({ ...held, certifications: event.target.value }))} />
        </EditField>
      </div>
    </div>
  );
}
