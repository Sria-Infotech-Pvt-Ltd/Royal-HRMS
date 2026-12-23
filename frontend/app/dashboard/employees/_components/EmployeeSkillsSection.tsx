"use client";

// Employee Skills in the full profile panel: Primary Skills and Secondary Skills as two cards. On the employee's own record
// (canEdit) "Edit Skills" opens both; Cancel and Save Changes are in the panel's fixed footer (SkillsEditFooter). Saving applies
// at once, with no HR approval. Elsewhere the cards are read-only (HR edits skills in Edit full record).

import { useEffect, useRef } from "react";
import SkillGroupCard from "@/components/employees/SkillGroupCard";
import { useT } from "@/hooks/useI18n";
import type { SkillsEditor } from "@/hooks/useSkillsEditor";
import type { EmployeeSkillLists } from "@/types/employeeSkill";

interface Props {
  /** Empty until the record has loaded: editing waits for it, because saving replaces both lists. */
  employeeUuid: string;
  skills: EmployeeSkillLists;
  isLoading: boolean;
  canEdit: boolean;
  editor: SkillsEditor;
  /** After a save: refresh what else shows the change (the record, the audit trail). */
  onSaved?: () => void;
}

export default function EmployeeSkillsSection({ employeeUuid, skills, isLoading, canEdit, editor, onSaved }: Props) {
  const t = useT();
  const sectionRef = useRef<HTMLElement>(null);
  const { isEditing } = editor;
  const { primary_skills: primary, secondary_skills: secondary } = editor.lists ?? editor.saved ?? skills;

  // The Edit button goes away when editing starts, so the keyboard moves to the section instead of the top of the page.
  useEffect(() => {
    if (isEditing) sectionRef.current?.focus({ preventScroll: true });
  }, [isEditing]);

  return (
    <section ref={sectionRef} tabIndex={-1} className={`rvcard emp-skills${isEditing ? " is-editing" : ""}`} aria-label={t("Employee Skills")}>
      <div className="emp-skills-head">
        <h4>{t("Employee Skills").toUpperCase()}</h4>
        {canEdit && employeeUuid && !isEditing && (
          <button type="button" className="rvbtn" onClick={() => editor.start(employeeUuid, { primary_skills: primary, secondary_skills: secondary }, onSaved)}>
            <i className="ti ti-edit" aria-hidden="true" /> {t("Edit Skills")}
          </button>
        )}
      </div>
      <SkillGroupCard
        kind="primary" title={t("Primary Skills")} description={t("Your main technical skills and areas of expertise.")}
        addLabel={t("Add Primary Skill")} skills={primary} otherSkills={secondary} isLoading={isLoading} editor={editor}
      />
      <SkillGroupCard
        kind="secondary" title={t("Secondary Skills")} description={t("Additional skills, tools and technologies you are familiar with.")}
        addLabel={t("Add Secondary Skill")} skills={secondary} otherSkills={primary} isLoading={isLoading} editor={editor}
      />
    </section>
  );
}
