"use client";

// Every skill on the employee's record in one place, for forms that do not edit the two lists themselves. Names written earlier in the
// old "Core skills" text are offered for the secondary skills; that text itself is never changed.

import { useT } from "@/hooks/useI18n";
import { addSkill, skillsFromText } from "@/lib/skillTags";

interface Props {
  primary: string[];
  secondary: string[];
  /** The old free text ("Python, Django"). */
  earlierText: string;
  onSecondaryChange: (skills: string[]) => void;
}

function SkillRow({ label, skills, className }: { label: string; skills: string[]; className: string }) {
  const t = useT();
  return (
    <div className="skill-summary-row">
      <dt>{label}</dt>
      <dd>{skills.length === 0 ? <span className="skill-card-empty">{t("None added")}</span> : skills.map(skill => <span key={skill} className={className}>{skill}</span>)}</dd>
    </div>
  );
}

export default function SkillsSummary({ primary, secondary, earlierText, onSecondaryChange }: Props) {
  const t = useT();
  const earlier = skillsFromText(earlierText, [...primary, ...secondary]);
  const addAll = (names: string[]) => onSecondaryChange(names.reduce((skills, name) => addSkill(skills, name, primary, "primary").skills, secondary));
  return (
    <div className="skill-summary">
      <dl>
        <SkillRow label={t("Primary Skills")} skills={primary} className="chip brand" />
        <SkillRow label={t("Secondary Skills")} skills={secondary} className="chip" />
      </dl>
      <p className="skill-summary-note">{t("Primary and secondary skills are changed under Employment & Assignment.")}</p>
      {earlier.length > 0 && (
        <div className="skill-summary-earlier">
          <p>{t("Written earlier as core skills. Add them to the secondary skills if they still apply:")}</p>
          <div>
            {earlier.map(name => (
              <button key={name} type="button" className="chip" aria-label={t("Add {skill} to the secondary skills", { skill: name })} onClick={() => addAll([name])}>
                <i className="ti ti-plus" aria-hidden="true" /> {name}
              </button>
            ))}
            {earlier.length > 1 && <button type="button" className="btn-link" onClick={() => addAll(earlier)}>{t("Add all")}</button>}
          </div>
        </div>
      )}
    </div>
  );
}
