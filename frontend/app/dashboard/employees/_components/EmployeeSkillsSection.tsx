"use client";

// Employee Skills in the full profile panel: a summary against the employee's role, then Primary Skills and Secondary Skills as two
// cards. The employee and HR (canEdit) open both cards with "Edit Skills" or one of the "Add" buttons; Cancel and Save Changes then stand
// at the end of the section (SkillsEditFooter). Saving applies at once, with no approval.

import { useEffect, useRef } from "react";
import SkillGroupCard from "@/components/employees/SkillGroupCard";
import SkillsOverview from "@/components/employees/SkillsOverview";
import SkillsEditFooter from "./SkillsEditFooter";
import { useT } from "@/hooks/useI18n";
import type { SkillsEditor } from "@/hooks/useSkillsEditor";
import type { EmployeeSkillLists, SkillNeeds } from "@/types/employeeSkill";

interface Props {
  /** Empty until the record has loaded: editing waits for it, because saving replaces both lists. */
  employeeUuid: string;
  skills: EmployeeSkillLists;
  isLoading: boolean;
  canEdit: boolean;
  editor: SkillsEditor;
  /** After a save: refresh what else shows the change (the record, the audit trail). */
  onSaved?: () => void;
  /** The skills compared with the employee's role; null while loading. */
  needs?: SkillNeeds | null;
}

export default function EmployeeSkillsSection({ employeeUuid, skills, isLoading, canEdit, editor, onSaved, needs = null }: Props) {
  const t = useT();
  const sectionRef = useRef<HTMLElement>(null);
  const { isEditing } = editor;
  const { primary_skills: primary, secondary_skills: secondary } = editor.lists ?? editor.saved ?? skills;

  // The Edit button goes away when editing starts, so the keyboard moves to the section instead of the top of the page, unless a search
  // box in it has the focus already.
  useEffect(() => {
    if (isEditing && !sectionRef.current?.contains(document.activeElement)) sectionRef.current?.focus({ preventScroll: true });
  }, [isEditing]);

  const canStart = canEdit && employeeUuid !== "" && !isEditing;
  const start = () => editor.start(employeeUuid, { primary_skills: primary, secondary_skills: secondary }, onSaved);
  const shared = { isLoading, editor, jobTitle: needs?.position ?? "", onStartEditing: canStart ? start : undefined };

  return (
    <section ref={sectionRef} tabIndex={-1} className={`rvcard emp-skills${isEditing ? " is-editing" : ""}`} aria-label={t("Employee Skills")}>
      <div className="emp-skills-head">
        <h4>{t("Employee Skills").toUpperCase()}</h4>
        {canStart && (
          <button type="button" className="rvbtn" onClick={start}>
            <i className="ti ti-edit" aria-hidden="true" /> {t("Edit Skills")}
          </button>
        )}
      </div>
      {needs && <SkillsOverview primaryCount={primary.length} secondaryCount={secondary.length} needs={needs} />}
      <div className="skill-groups">
        <SkillGroupCard
          kind="primary" title={t("Primary Skills")} description={t("Your main technical skills and areas of expertise.")}
          addLabel={t("Add Primary Skill")} skills={primary} otherSkills={secondary} {...shared}
        />
        <SkillGroupCard
          kind="secondary" title={t("Secondary Skills")} description={t("Additional skills, tools and technologies you are familiar with.")}
          addLabel={t("Add Secondary Skill")} skills={secondary} otherSkills={primary} {...shared}
        />
      </div>
      {isEditing && <SkillsEditFooter editor={editor} />}
    </section>
  );
}
