"use client";

// Primary and secondary skills in the record's Employment & Assignment card. On the employee's own record (canEdit) an Edit
// button opens both lists; Save applies them at once, with no HR approval. Elsewhere the rows are read-only (HR edits skills
// in Edit full record).

import { useState } from "react";
import SkillTagInput from "@/components/SkillTagInput";
import SkillChips from "@/components/employees/SkillChips";
import { useT } from "@/hooks/useI18n";
import { useSaveSkills } from "@/hooks/useSaveSkills";
import type { EmployeeSkillLists } from "@/types/employeeSkill";
import { Row } from "./EmployeeDrawerParts";

interface Props {
  /** Empty until the record has loaded: editing waits for it, because saving replaces both lists. */
  employeeUuid: string;
  primarySkills: string[] | undefined;
  secondarySkills: string[] | undefined;
  canEdit: boolean;
  /** After a save: refresh what else shows the change (the record, the audit trail). */
  onSaved?: () => void;
}

export default function EmployeeSkillsRows({ employeeUuid, primarySkills, secondarySkills, canEdit, onSaved }: Props) {
  const t = useT();
  const { save, isSaving, error, clearError } = useSaveSkills(employeeUuid);
  const [saved, setSaved] = useState<EmployeeSkillLists | null>(null);   // shown until the record is opened again
  const [draft, setDraft] = useState<EmployeeSkillLists | null>(null);   // null = not editing
  const shown = saved ?? { primary_skills: primarySkills ?? [], secondary_skills: secondarySkills ?? [] };

  async function handleSave() {
    if (!draft) return;
    const result = await save(draft);
    if (!result) return;
    setSaved(result);
    setDraft(null);
    onSaved?.();
  }

  if (draft) {
    return (
      <div style={{ display: "grid", gap: 10, padding: "8px 0" }}>
        {/* Above the inputs: leaving an input adds the typed skill, which would move buttons placed below it mid-click. */}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="btn btn-ghost btn-sm" disabled={isSaving} onClick={() => { setDraft(null); clearError(); }}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-filled btn-sm" disabled={isSaving} onClick={handleSave}>
            {isSaving ? t("Saving…") : t("Save")}
          </button>
        </div>
        {error && <span className="field-error-msg" role="alert">{error}</span>}
        <SkillTagInput
          label={t("Primary Skills")} value={draft.primary_skills} otherSkills={draft.secondary_skills} otherKind="secondary"
          placeholder={t("e.g. Python, SAP ABAP, Financial Accounting")} disabled={isSaving}
          onChange={skills => setDraft({ ...draft, primary_skills: skills })}
        />
        <SkillTagInput
          label={t("Secondary Skills")} value={draft.secondary_skills} otherSkills={draft.primary_skills} otherKind="primary"
          placeholder={t("e.g. SQL, Git, Communication")} disabled={isSaving}
          onChange={skills => setDraft({ ...draft, secondary_skills: skills })}
        />
        <p style={{ margin: 0, fontSize: 11.5, color: "var(--muted)" }}>
          {t("Type a skill and press Enter. A skill can be in only one of the two lists.")}
        </p>
      </div>
    );
  }

  return (
    <>
      <Row label={t("Primary skills")} valueNode={<SkillChips skills={shown.primary_skills} kind="primary" />} />
      <Row label={t("Secondary skills")} valueNode={<SkillChips skills={shown.secondary_skills} kind="secondary" />} />
      {canEdit && employeeUuid && (
        <div style={{ display: "flex", justifyContent: "flex-end", paddingTop: 6 }}>
          <button
            type="button" className="btn btn-outline btn-sm" aria-label={`${t("Edit")} — ${t("Primary skills")}, ${t("Secondary skills")}`}
            onClick={() => setDraft(shown)}
          >
            <i className="ti ti-edit" aria-hidden="true" /> {t("Edit")}
          </button>
        </div>
      )}
    </>
  );
}
