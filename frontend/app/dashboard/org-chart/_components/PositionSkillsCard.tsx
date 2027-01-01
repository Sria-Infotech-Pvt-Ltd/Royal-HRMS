"use client";

// Organisation chart > a position: the skills it needs. They are compared with the skills of the person who holds the position, on that
// person's record. Changing them needs org_structure.edit.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { usePositionSkills } from "@/hooks/usePositionSkills";
import PositionSkillsModal from "./PositionSkillsModal";
import "./positionSkills.css";

interface Props {
  positionId: string;
  positionTitle: string;
}

export default function PositionSkillsCard({ positionId, positionTitle }: Props) {
  const t = useT();
  const canEdit = usePermission("org_structure.edit");
  const { data, loading, error, isSaving, save } = usePositionSkills(positionId);
  const [isEditing, setIsEditing] = useState(false);
  const skills = data?.skills ?? [];

  return (
    <section className="role-skills" aria-label={t("Skills this role needs")}>
      <div className="role-skills-head">
        <h4>{t("Skills this role needs")}</h4>
        {canEdit && data?.is_ready && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setIsEditing(true)}>
            <i className="ti ti-edit" aria-hidden="true" /> {skills.length > 0 ? t("Edit") : t("Add skills")}
          </button>
        )}
      </div>
      {loading && !data && <p role="status">{t("Loading…")}</p>}
      {error && <p role="alert" style={{ color: "var(--error)" }}>{error}</p>}
      {data && !data.is_ready && <p>{t(data.waiting_message)}</p>}
      {data?.is_ready && skills.length === 0 && <p>{t("No skills written down yet. Once they are, the record of the person in this position shows what is missing.")}</p>}
      {skills.length > 0 && (
        <ul>
          {skills.map(skill => (
            <li key={skill.skill_name}>
              <span className={skill.importance === "required" ? "chip brand" : "chip"}>{skill.importance === "required" ? t("Required") : t("Helpful")}</span>
              <b>{skill.skill_name}</b>
              {skill.responsibility && <span className="role-skills-for">{t("for {responsibility}", { responsibility: skill.responsibility })}</span>}
            </li>
          ))}
        </ul>
      )}
      {isEditing && <PositionSkillsModal positionTitle={positionTitle} skills={skills} isSaving={isSaving} onSave={save} onClose={() => setIsEditing(false)} />}
    </section>
  );
}
