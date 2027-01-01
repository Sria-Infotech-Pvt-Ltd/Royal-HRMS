"use client";

// A searchable multi-value skill input: chosen skills show as removable chips; the list opens with the skills that fit the job title;
// type a name and press Enter (or a comma) to add it, Backspace on an empty box removes the last one, arrow keys move through the suggestions. Used for Primary and
// Secondary Skills (Hire, Edit full record). The rules (lib/skillTags) match the server's.

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { useSkillSuggestions } from "@/hooks/useSkillSuggestions";
import { SKILL_MAX_LENGTH, addSkill, availableSuggestions, removeSkill, type SkillProblem } from "@/lib/skillTags";

interface Props {
  label: string;
  value: string[];
  onChange: (skills: string[]) => void;
  /** The other list (secondary for the primary box, and the other way round): a skill cannot be in both. */
  otherSkills: string[];
  otherKind: "primary" | "secondary";
  placeholder?: string;
  disabled?: boolean;
  /** Ask the server for suggestions (names already in use are offered only to people who manage records). */
  isSuggesting?: boolean;
  /** Puts the skills usual in this job first in the list. */
  jobTitle?: string;
  /** The server's message for this field, if it refused the list. */
  serverError?: string | null;
}

export default function SkillTagInput({
  label, value, onChange, otherSkills, otherKind, placeholder, disabled = false, isSuggesting = true, jobTitle = "", serverError,
}: Props) {
  const t = useT();
  const inputId = useId();
  const listId = useId();
  const [draft, setDraft] = useState("");
  const [problem, setProblem] = useState<SkillProblem | null>(null);
  const [highlighted, setHighlighted] = useState(-1);
  const [isFocused, setIsFocused] = useState(false);
  const [isClosed, setIsClosed] = useState(false);   // with Escape, until typing goes on or the box is entered again
  const typed = draft.trim().toLocaleLowerCase();
  const suggestions = useSkillSuggestions(draft, { isEnabled: isSuggesting && !disabled && isFocused, jobTitle, chosen: [...value, ...otherSkills] });
  const options = availableSuggestions(suggestions, value, otherSkills).filter(name => name.toLocaleLowerCase().includes(typed)).slice(0, 8);
  const isOpen = isFocused && !isClosed && !problem && options.length > 0;
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (isOpen) listRef.current?.scrollIntoView?.({ block: "nearest" });   // the boxes stand at the end of a long form
  }, [isOpen, options.length]);

  function add(raw: string) {
    const result = addSkill(value, raw, otherSkills, otherKind);
    setProblem(result.problem);
    if (!result.problem) {
      onChange(result.skills);
      setDraft("");
      setHighlighted(-1);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      if (isOpen && highlighted >= 0) add(options[highlighted]);
      else if (draft.trim()) add(draft);
    } else if (event.key === "Backspace" && !draft && value.length > 0) {
      onChange(value.slice(0, -1));
    } else if (event.key === "ArrowDown" && isOpen) {
      event.preventDefault();
      setHighlighted(index => Math.min(index + 1, options.length - 1));
    } else if (event.key === "ArrowUp" && isOpen) {
      event.preventDefault();
      setHighlighted(index => Math.max(index - 1, -1));
    } else if (event.key === "Escape" && (draft || isOpen)) {
      event.preventDefault();
      event.stopPropagation();   // closes the list, not the window it is in
      setDraft("");
      setHighlighted(-1);
      setIsClosed(true);
    }
  }

  const message = problem ? t(problem.message, problem.params) : serverError ?? null;

  return (
    <div className="f skill-tags">
      <label htmlFor={inputId}>
        {label}
        {value.length > 0 && !disabled && (
          <button type="button" className="skill-tags-clear" onClick={() => { onChange([]); setProblem(null); }}>{t("Clear all")}</button>
        )}
      </label>
      <div className={`finput skill-tags-box${disabled ? " is-disabled" : ""}`} onClick={() => document.getElementById(inputId)?.focus()}>
        {value.map(skill => (
          <span key={skill} className={otherKind === "secondary" ? "chip brand" : "chip"}>
            {skill}
            {!disabled && (
              <button type="button" aria-label={t("Remove {skill}", { skill })} onClick={event => { event.stopPropagation(); onChange(removeSkill(value, skill)); }}>
                <i className="ti ti-x" aria-hidden="true" />
              </button>
            )}
          </span>
        ))}
        <input
          id={inputId} value={draft} disabled={disabled} maxLength={SKILL_MAX_LENGTH + 20}
          placeholder={value.length === 0 ? placeholder : undefined}
          role="combobox" aria-expanded={isOpen} aria-controls={listId} aria-autocomplete="list"
          aria-activedescendant={isOpen && highlighted >= 0 ? `${listId}-${highlighted}` : undefined}
          aria-invalid={message ? true : undefined}
          onChange={event => { setDraft(event.target.value); setHighlighted(-1); setIsClosed(false); if (problem) setProblem(null); }}
          onKeyDown={onKeyDown}
          onFocus={() => { setIsFocused(true); setIsClosed(false); }}
          onBlur={() => { setIsFocused(false); if (draft.trim()) add(draft); }}
        />
      </div>
      {isOpen && (
        <ul id={listId} ref={listRef} role="listbox" className="skill-tags-list" aria-label={t("Suggestions")}>
          {options.map((option, index) => (
            <li
              key={option} id={`${listId}-${index}`} role="option" aria-selected={index === highlighted}
              className={index === highlighted ? "is-on" : undefined}
              onMouseDown={event => { event.preventDefault(); add(option); }}
            >
              {option}
            </li>
          ))}
        </ul>
      )}
      <FieldError message={message} />
    </div>
  );
}
