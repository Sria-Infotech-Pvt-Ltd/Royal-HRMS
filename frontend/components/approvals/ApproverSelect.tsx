"use client";

import SearchableSelect from "@/components/SearchableSelect";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import type { ApproverOption, PersonRef } from "@/types/approvers";
import { optionLabel, personLine } from "./approverLabels";

interface Props {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: ApproverOption[];
  placeholder: string;
  hint?: string;
  error?: string;
  disabled?: boolean;
  /** The person already assigned, so they stay selectable (and labelled) even if they would no longer be offered. */
  assigned?: PersonRef | null;
  list?: MasterListState;
}

/** One approver, picked from a list that can be searched: each choice shows name, role, branch and department. */
export default function ApproverSelect({ label, value, onChange, options, placeholder, hint, error, disabled, assigned, list }: Props) {
  const t = useT();
  const choices = options.map(person => ({ value: person.id, label: optionLabel(person) }));
  if (value && assigned?.id === value && !options.some(person => person.id === value)) {
    choices.unshift({ value, label: t("{person} (no longer eligible)", { person: personLine(assigned) }) });
  }
  if (value) choices.unshift({ value: "", label: t("Clear this choice") });
  return (
    <div className="f">
      <label>{label}</label>
      <SearchableSelect value={value} onChange={onChange} options={choices} placeholder={placeholder} disabled={disabled} searchPlaceholder={t("Search by name, role, branch or department…")} master={list && !disabled ? { kind: "employee", list } : undefined} />
      {hint && <small style={{ display: "block", marginTop: 4, color: "var(--on-variant)" }}>{hint}</small>}
      <FieldError message={error} />
    </div>
  );
}
