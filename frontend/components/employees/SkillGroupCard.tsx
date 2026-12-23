"use client";

// One group of skills (primary or secondary) as a card: what the group is for, its skills as chips and, while editing, a
// remove button on each chip and an "add" button that opens the searchable dropdown.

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
}

export default function SkillGroupCard({ kind, title, description, addLabel, skills, otherSkills, isLoading, editor }: Props) {
  const t = useT();
  const titleId = useId();
  const [isAdding, setIsAdding] = useState(false);
  const field = editor.fields?.[kind];

  return (
    <section className={`skill-card is-${kind}`} aria-labelledby={titleId}>
      <header>
        <i className={`ti ${kind === "primary" ? "ti-star" : "ti-tools"}`} aria-hidden="true" />
        <div>
          <h5 id={titleId}>{title}</h5>
          <p>{description}</p>
        </div>
        {!isLoading && <span className="skill-card-count">{skills.length}</span>}
      </header>

      {isLoading && <p className="skill-card-empty" role="status">{t("Loading…")}</p>}
      {!isLoading && skills.length === 0 && <p className="skill-card-empty">{t("None added")}</p>}
      {skills.length > 0 && (
        <ul className="skill-card-chips">
          {skills.map(skill => (
            <li key={skill} className={kind === "primary" ? "chip brand" : "chip"}>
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

      {field && (isAdding || field.query ? (
        <SkillSearchBox
          label={addLabel} query={field.query} chosen={[...skills, ...otherSkills]} isDisabled={editor.isSaving}
          problem={field.problem ? t(field.problem.message, field.problem.params) : null}
          onQueryChange={query => editor.setQuery(kind, query)} onAdd={skill => editor.add(kind, skill)} onClose={() => setIsAdding(false)}
        />
      ) : (
        <button type="button" className="skill-card-add" disabled={editor.isSaving} onClick={() => setIsAdding(true)}>
          <i className="ti ti-plus" aria-hidden="true" /> {addLabel}
        </button>
      ))}
    </section>
  );
}
