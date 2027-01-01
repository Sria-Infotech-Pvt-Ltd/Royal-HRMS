"use client";

// Searchable dropdown for skills: it opens with the ones that fit the job title and the skills already chosen; type to filter, pick
// with the mouse or the arrow keys and Enter, or add a name the list does not have. Escape closes it. The caller keeps the text and says
// why a name was refused. Normally one skill is added after another; with `isSingle` picking only fills the box (a form does the rest).

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { useSkillSuggestions } from "@/hooks/useSkillSuggestions";
import { SKILL_MAX_LENGTH, availableSuggestions, normalizeSkill } from "@/lib/skillTags";

interface Props {
  label: string;
  query: string;
  onQueryChange: (query: string) => void;
  onAdd: (skill: string) => void;
  onClose: () => void;
  /** Skills already in either list: not offered again. */
  chosen: string[];
  problem: string | null;
  isDisabled: boolean;
  /** False where the open list would cover what is already on the screen. */
  shouldFocus?: boolean;
  /** Puts the skills usual in this job first. */
  jobTitle?: string;
  isSingle?: boolean;
  placeholder?: string;
  /** For a visible label of the caller's own; `label` names the box otherwise. */
  inputId?: string;
}

export default function SkillSearchBox({
  label, query, onQueryChange, onAdd, onClose, chosen, problem, isDisabled, shouldFocus = true, jobTitle = "", isSingle = false, placeholder, inputId,
}: Props) {
  const t = useT();
  const listId = useId();
  const listRef = useRef<HTMLUListElement>(null);
  const [isFocused, setIsFocused] = useState(false);
  const [highlighted, setHighlighted] = useState(-1);
  const [isPicked, setIsPicked] = useState(false);   // isSingle: a name was picked, so the list stays closed until typing goes on or the box is entered again

  const typed = normalizeSkill(query);
  const lowered = typed.toLocaleLowerCase();
  // Filtered here too: the server's answer to the previous letters stays until the next one arrives.
  const suggestions = useSkillSuggestions(query, { isEnabled: isFocused && !isDisabled, jobTitle, chosen });
  const matches = availableSuggestions(suggestions, chosen, []).filter(name => name.toLocaleLowerCase().includes(lowered)).slice(0, 8);
  const exact = matches.find(name => name.toLocaleLowerCase() === lowered);
  const isNew = !isSingle && typed !== "" && !exact && !chosen.some(name => name.toLocaleLowerCase() === lowered);
  const options = isNew ? [...matches, typed] : matches;
  const isOpen = isFocused && !isDisabled && !problem && !isPicked && (!isSingle || options.length > 0);

  useEffect(() => {
    if (isOpen) listRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [isOpen, options.length]);

  function add(skill: string) {
    onAdd(skill);
    setHighlighted(-1);
    setIsPicked(isSingle);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (isSingle && (event.key === "," || (event.key === "Enter" && !(isOpen && options[highlighted])))) return;   // the form's own keys
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      if (options[highlighted]) add(options[highlighted]);
      else add(exact ?? query);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setHighlighted(index => Math.max(-1, Math.min(index + step, options.length - 1)));
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setIsPicked(isSingle);
      if (!isSingle) onQueryChange("");
      onClose();
    }
  }

  return (
    <div className="skill-search">
      <div className="skill-search-field">
        <i className="ti ti-search" aria-hidden="true" />
        <input
          id={inputId} autoFocus={shouldFocus} className="finput" value={query} disabled={isDisabled} maxLength={SKILL_MAX_LENGTH + 20}
          placeholder={placeholder ?? t("Search or type a skill")} aria-label={inputId ? undefined : label} autoComplete="off"
          role="combobox" aria-expanded={isOpen} aria-controls={listId} aria-autocomplete="list" aria-invalid={problem ? true : undefined}
          aria-activedescendant={isOpen && options[highlighted] ? `${listId}-${highlighted}` : undefined}
          onChange={event => { onQueryChange(event.target.value); setHighlighted(-1); setIsPicked(false); }}
          onKeyDown={onKeyDown} onFocus={() => setIsFocused(true)}
          onBlur={() => { setIsFocused(false); setIsPicked(false); if (!typed) { onQueryChange(""); onClose(); } }}
        />
      </div>
      {isOpen && (
        <ul id={listId} ref={listRef} role="listbox" aria-label={t("Suggestions")} className="skill-search-list">
          {options.map((option, index) => (
            <li
              key={option} id={`${listId}-${index}`} role="option" aria-selected={index === highlighted}
              className={index === highlighted ? "is-on" : undefined}
              onMouseDown={event => { event.preventDefault(); add(option); }}   // before blur, so the box keeps the focus
            >
              {isNew && index === options.length - 1
                ? <><i className="ti ti-plus" aria-hidden="true" /> {t("Add “{skill}” as a new skill", { skill: option })}</>
                : option}
            </li>
          ))}
          {options.length === 0 && (
            <li role="presentation" className="is-hint" onMouseDown={event => event.preventDefault()}>
              {typed ? t("This skill is already added.") : t("Type to search, or add your own skill.")}
            </li>
          )}
        </ul>
      )}
      <FieldError message={problem} />
    </div>
  );
}
