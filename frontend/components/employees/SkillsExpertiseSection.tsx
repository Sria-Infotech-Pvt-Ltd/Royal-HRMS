"use client";

// Employment & Assignment → Skills & Expertise: Primary Skills and Secondary Skills, each a multi-value chip input. Both
// optional. Used by the Hire wizard's Employment step and Edit full record; the server applies the same rules on save.

import SkillTagInput from "@/components/SkillTagInput";
import { useT } from "@/hooks/useI18n";

export interface SkillsValue {
  primary_skills?: string[];
  secondary_skills?: string[];
}

interface Props {
  value: SkillsValue;
  onChange: (next: Required<SkillsValue>) => void;
  errors?: { primary_skills?: string; secondary_skills?: string };
  disabled?: boolean;
  /** The lists open with the skills usual in this job. */
  jobTitle?: string;
}

export default function SkillsExpertiseSection({ value, onChange, errors, disabled = false, jobTitle }: Props) {
  const t = useT();
  const primary = value.primary_skills ?? [];
  const secondary = value.secondary_skills ?? [];
  return (
    <>
      <div className="divider" />
      <div className="sechead">{t("SKILLS & EXPERTISE")}</div>
      <div className="g2">
        <SkillTagInput
          label={t("Primary Skills")} value={primary} otherSkills={secondary} otherKind="secondary" disabled={disabled} jobTitle={jobTitle}
          placeholder={t("e.g. Python, SAP ABAP, Financial Accounting")} serverError={errors?.primary_skills}
          onChange={skills => onChange({ primary_skills: skills, secondary_skills: secondary })}
        />
        <SkillTagInput
          label={t("Secondary Skills")} value={secondary} otherSkills={primary} otherKind="primary" disabled={disabled} jobTitle={jobTitle}
          placeholder={t("e.g. SQL, Git, Communication")} serverError={errors?.secondary_skills}
          onChange={skills => onChange({ primary_skills: primary, secondary_skills: skills })}
        />
      </div>
      <p style={{ margin: "4px 0 0", fontSize: 11.5, color: "var(--muted)" }}>
        {t("Type a skill and press Enter. A skill can be in only one of the two lists.")}
      </p>
    </>
  );
}
