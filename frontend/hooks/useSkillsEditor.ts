"use client";

// Editing one employee's primary and secondary skills in the full profile panel. The panel owns this state because its close
// button and its footer need it as much as the skills section does. A name still in a search box counts as an unsaved change
// and is added on save, so nothing typed is lost silently.

import { useEffect, useState } from "react";
import { confirmDialog } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useSaveSkills } from "@/hooks/useSaveSkills";
import { addSkill, countSkillChanges, normalizeSkill, removeSkill, type SkillProblem } from "@/lib/skillTags";
import type { EmployeeSkillLists } from "@/types/employeeSkill";

export type SkillKind = "primary" | "secondary";

interface SearchField { query: string; problem: SkillProblem | null }

interface Session {
  employeeUuid: string;
  original: EmployeeSkillLists;
  lists: EmployeeSkillLists;
  fields: Record<SkillKind, SearchField>;
  onSaved?: () => void;
}

const EMPTY_FIELD: SearchField = { query: "", problem: null };
const listKey = (kind: SkillKind) => (kind === "primary" ? "primary_skills" : "secondary_skills");
const otherKind = (kind: SkillKind): SkillKind => (kind === "primary" ? "secondary" : "primary");

/** The session after adding `raw` to a list, or with the reason it was refused beside that list's search box. */
function withSkill(session: Session, kind: SkillKind, raw: string): Session {
  const other = otherKind(kind);
  const { skills, problem } = addSkill(session.lists[listKey(kind)], raw, session.lists[listKey(other)], other);
  return {
    ...session,
    lists: { ...session.lists, [listKey(kind)]: skills },
    fields: { ...session.fields, [kind]: problem ? { query: raw, problem } : EMPTY_FIELD },
  };
}

/** Skills added, removed, or typed and not added yet. */
function countChanges({ lists, original, fields }: Session): number {
  const typed = [fields.primary, fields.secondary].filter(field => normalizeSkill(field.query) !== "").length;
  return typed + countSkillChanges(original.primary_skills, lists.primary_skills) + countSkillChanges(original.secondary_skills, lists.secondary_skills);
}

export function useSkillsEditor() {
  const t = useT();
  const { showToast } = useToast();
  const { save: saveLists, isSaving, error, clearError } = useSaveSkills();
  const [session, setSession] = useState<Session | null>(null);              // null = not editing
  const [saved, setSaved] = useState<EmployeeSkillLists | null>(null);       // shown until the panel is opened again

  const changeCount = session === null ? 0 : countChanges(session);
  const isDirty = changeCount > 0;

  useEffect(() => {
    if (!isDirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isDirty]);

  function start(employeeUuid: string, lists: EmployeeSkillLists, onSaved?: () => void) {
    clearError();
    setSession({ employeeUuid, original: lists, lists, fields: { primary: EMPTY_FIELD, secondary: EMPTY_FIELD }, onSaved });
  }

  function cancel() {
    clearError();
    setSession(null);
  }

  function setQuery(kind: SkillKind, query: string) {
    setSession(current => current && { ...current, fields: { ...current.fields, [kind]: { query, problem: null } } });
  }

  function add(kind: SkillKind, raw: string) {
    setSession(current => current && withSkill(current, kind, raw));
  }

  function remove(kind: SkillKind, skill: string) {
    setSession(current => current && { ...current, lists: { ...current.lists, [listKey(kind)]: removeSkill(current.lists[listKey(kind)], skill) } });
  }

  async function save() {
    if (!session || isSaving) return;
    let ready = session;
    for (const kind of ["primary", "secondary"] as const) {
      if (normalizeSkill(ready.fields[kind].query)) ready = withSkill(ready, kind, ready.fields[kind].query);
    }
    setSession(ready);
    if (ready.fields.primary.problem || ready.fields.secondary.problem) return;
    const result = await saveLists(ready.employeeUuid, ready.lists);
    if (!result) return;
    setSaved(result);
    setSession(null);
    showToast(t("Skills saved."), "success");
    ready.onSaved?.();
  }

  /** Added since editing started, so not saved yet. */
  function isNew(kind: SkillKind, skill: string): boolean {
    return session !== null && !session.original[listKey(kind)].includes(skill);
  }

  /** True when the panel may close: nothing unsaved, or the person chose to discard it. */
  async function confirmClose(): Promise<boolean> {
    if (isSaving) return false;
    if (!isDirty) return true;
    return confirmDialog({
      title: t("Discard unsaved changes?"), body: t("Your changes to the skills have not been saved. Close without saving?"),
      confirmLabel: t("Discard changes"), danger: true,
    });
  }

  return {
    isEditing: session !== null, lists: session?.lists ?? null, fields: session?.fields ?? null, saved,
    isDirty, changeCount, isNew, isSaving, error, start, cancel, setQuery, add, remove, save, confirmClose,
  };
}

export type SkillsEditor = ReturnType<typeof useSkillsEditor>;
