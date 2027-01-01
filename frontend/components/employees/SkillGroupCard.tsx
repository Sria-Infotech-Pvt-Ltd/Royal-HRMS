"use client";

// One group of skills (primary or secondary) as a card: what the group is for, its skills as chips and, while editing, a
// remove button on each chip (one added just now is marked until it is saved) and an "add" button that opens the searchable dropdown. Whoever may edit also sees the "add" button before
// that: it starts the editing (onStartEditing).

import { useId, useState } from "react";
import SkillSearchBox from "@/components/employees/SkillSearchBox";
import { useT } from "@/hooks/useI18n";
import type { SkillKind, SkillsEditor } from "@/hooks/useSkillsEditor";

interface Props {
  kind: SkillKind;
  title: string;
  description: string;
  addLabel: string;
  skills: string[];
  otherSkills: string[];
  isLoading: boolean;
  editor: SkillsEditor;
  /** The dropdown puts the skills usual in this job first. */
  jobTitle: string;
  /** Left out when the person may not edit, or is editing already. */
  onStartEditing?: () => void;
}

export default function SkillGroupCard({ kind, title, description, addLabel, skills, otherSkills, isLoading, editor, jobTitle, onStartEditing }: Props) {
  const t = useT();
  const titleId = useId();
  const [isAdding, setIsAdding] = useState(false);
  const field = editor.fields?.[kind];
  const [wasEditing, setWasEditing] = useState(editor.isEditing);
  if (wasEditing !== editor.isEditing) {   // saved or cancelled: the box does not open by itself the next time
    setWasEditing(editor.isEditing);
    if (!editor.isEditing) setIsAdding(false);
  }

  return (
    <section className={`skill-card is-${kind}`} aria-labelledby={titleId}>
      <header>
        <i className={`ti ${kind === "primary" ? "ti-star" : "ti-tools"}`} aria-hidden="true" />
        <div>
          <div className="skill-card-title">
            <h5 id={titleId}>{title}</h5>
            {!isLoading && <span className="skill-card-count">{skills.length}</span>}
          </div>
          <p>{description}</p>
        </div>
      </header>

      {isLoading && <p className="skill-card-empty" role="status">{t("Loading…")}</p>}
      {!isLoading && skills.length === 0 && <p className="skill-card-empty">{t("None added")}</p>}
      {skills.length > 0 && (
        <ul className="skill-card-chips">
          {skills.map(skill => (
            <li key={skill} className={`chip${kind === "primary" ? " brand" : ""}${editor.isNew(kind, skill) ? " is-new" : ""}`} title={editor.isNew(kind, skill) ? t("Not saved yet") : undefined}>
              <span>{skill}</span>
              {editor.isEditing && (
                <button type="button" disabled={editor.isSaving} aria-label={t("Remove {skill}", { skill })} onClick={() => editor.remove(kind, skill)}>
                  <i className="ti ti-x" aria-hidden="true" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {field && (isAdding || field.query) && (
        <SkillSearchBox
          label={addLabel} query={field.query} chosen={[...skills, ...otherSkills]} isDisabled={editor.isSaving} jobTitle={jobTitle}
          problem={field.problem ? t(field.problem.message, field.problem.params) : null}
          onQueryChange={query => editor.setQuery(kind, query)} onAdd={skill => editor.add(kind, skill)} onClose={() => setIsAdding(false)}
        />
      )}
      {(field ? !isAdding && !field.query : onStartEditing) && (
        <button type="button" className="skill-card-add" disabled={editor.isSaving} onClick={() => { onStartEditing?.(); setIsAdding(true); }}>
          <i className="ti ti-plus" aria-hidden="true" /> {addLabel}
        </button>
      )}
    </section>
  );
}
