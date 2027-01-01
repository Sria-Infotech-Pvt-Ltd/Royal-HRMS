"use client";

// The list of skills a position needs, edited as a whole: each with whether it is required or helpful, and what it is needed for.

import { useState } from "react";
import Modal from "@/components/Modal";
import SkillSearchBox from "@/components/employees/SkillSearchBox";
import { useT } from "@/hooks/useI18n";
import { parseApiError } from "@/lib/apiError";
import { addSkill } from "@/lib/skillTags";
import type { NeededSkill, SkillImportance } from "@/types/employeeSkill";

const MAX_POSITION_SKILLS = 30;      // services_position_skills on the server
const RESPONSIBILITY_LENGTH = 200;

interface Props {
  positionTitle: string;
  skills: NeededSkill[];
  isSaving: boolean;
  onSave: (skills: NeededSkill[]) => Promise<void>;
  onClose: () => void;
}

export default function PositionSkillsModal({ positionTitle, skills, isSaving, onSave, onClose }: Props) {
  const t = useT();
  const [rows, setRows] = useState<NeededSkill[]>(skills);
  const [query, setQuery] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const names = rows.map(row => row.skill_name);

  function change(name: string, patch: Partial<NeededSkill>) {
    setRows(current => current.map(row => (row.skill_name === name ? { ...row, ...patch } : row)));
  }

  /** The rows with `raw` added; null when it was refused (the reason shows beside the box). */
  function withAdded(raw: string): NeededSkill[] | null {
    if (rows.length >= MAX_POSITION_SKILLS) {
      setProblem(t("A role can have up to {count} skills.", { count: MAX_POSITION_SKILLS }));
      return null;
    }
    const { skills: added, problem: refusal } = addSkill(names, raw, [], "secondary");
    setProblem(refusal ? t(refusal.message, refusal.params) : null);
    if (refusal) return null;
    setQuery("");
    return [...rows, { skill_name: added[added.length - 1], importance: "required", responsibility: "" }];
  }

  function add(raw: string) {
    const next = withAdded(raw);
    if (next) setRows(next);
  }

  async function save() {
    const next = query.trim() ? withAdded(query) : rows;   // a name still in the box counts too
    if (!next) return;
    setRows(next);
    try {
      await onSave(next.map(row => ({ ...row, responsibility: row.responsibility.trim() })));
      onClose();
    } catch (err: unknown) {
      setProblem(parseApiError(err, t("Failed to save the skills.")).message);
    }
  }

  return (
    <Modal
      title={t("Skills for {position}", { position: positionTitle })} onClose={onClose} closeDisabled={isSaving} maxWidth={720} scrollBody
      footer={(
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={save} disabled={isSaving}>{isSaving ? t("Saving…") : t("Save")}</button>
        </>
      )}
    >
      <div className="role-skills-form">
        <SkillSearchBox label={t("Add skills")} query={query} chosen={names} problem={problem} isDisabled={isSaving} shouldFocus={skills.length === 0} jobTitle={positionTitle}
          onQueryChange={value => { setQuery(value); setProblem(null); }} onAdd={add} onClose={() => setQuery("")} />
        {rows.map(row => (
          <div key={row.skill_name} className="role-skills-row">
            <b>{row.skill_name}</b>
            <select className="field-input" value={row.importance} disabled={isSaving} aria-label={t("Importance of {skill}", { skill: row.skill_name })}
              onChange={event => change(row.skill_name, { importance: event.target.value === "helpful" ? "helpful" : "required" satisfies SkillImportance })}>
              <option value="required">{t("Required")}</option>
              <option value="helpful">{t("Helpful")}</option>
            </select>
            <input className="field-input" value={row.responsibility} maxLength={RESPONSIBILITY_LENGTH} disabled={isSaving} placeholder={t("Needed for (optional), e.g. monthly payroll")}
              aria-label={t("What {skill} is needed for", { skill: row.skill_name })} onChange={event => change(row.skill_name, { responsibility: event.target.value })} />
            <button type="button" className="btn btn-ghost btn-sm" disabled={isSaving} aria-label={t("Remove {skill}", { skill: row.skill_name })}
              onClick={() => setRows(current => current.filter(other => other.skill_name !== row.skill_name))}>
              <i className="ti ti-trash" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </Modal>
  );
}
