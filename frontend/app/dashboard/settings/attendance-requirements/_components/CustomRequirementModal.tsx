"use client";

// Create or edit a requirement HR makes themselves: a name, the statement the employee confirms, and who it applies to
// (branches, org units, designations; leave all empty for everyone). A new requirement starts OFF.
import { useState } from "react";
import Modal from "@/components/Modal";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { CustomRequirementInput, CustomRequirementScope, RequirementEmployee, RequirementOptions, RequirementSetting } from "@/types/attendanceRequirements";
import PickDropdown, { type PickEntry } from "./PickDropdown";

const NAME_MAX = 120;
const STATEMENT_MAX = 1000;
type ScopeKey = keyof CustomRequirementScope;

interface Props {
  existing: RequirementSetting | null;
  options: RequirementOptions | undefined;
  optionsList: MasterListState;
  isSaving: boolean;
  onSave: (input: CustomRequirementInput) => void;
  onClose: () => void;
}

export default function CustomRequirementModal({ existing, options, optionsList, isSaving, onSave, onClose }: Props) {
  const t = useT();
  const [label, setLabel] = useState(existing?.label ?? "");
  const [statement, setStatement] = useState(existing?.statement ?? "");
  const [scope, setScope] = useState<CustomRequirementScope>(existing?.scope ?? {});
  // Names of the people picked so far (the list only holds the current search's matches).
  const [people, setPeople] = useState<RequirementEmployee[]>(existing?.scopeEmployees ?? []);
  const [search, setSearch] = useState("");
  const found = useFetch<RequirementEmployee[]>(API.attendance.requirements.customEmployees(useDebouncedValue(search)));
  const isValid = label.trim().length >= 3 && statement.trim().length >= 10;

  function toggle(key: ScopeKey, id: string) {
    setScope(current => {
      const list = current[key] ?? [];
      return { ...current, [key]: list.includes(id) ? list.filter(entry => entry !== id) : [...list, id] };
    });
  }

  function togglePerson(entry: PickEntry) {
    toggle("employees", entry.id);
    setPeople(list => (list.some(person => person.id === entry.id) ? list : [...list, { id: entry.id, name: entry.name, code: entry.hint ?? "" }]));
  }

  const named = (key: ScopeKey, entries: PickEntry[]): PickEntry[] => entries.filter(entry => (scope[key] ?? []).includes(entry.id));
  const branchEntries = options?.branches ?? [];
  const unitEntries = options?.orgUnits ?? [];
  const designationEntries = (options?.designations ?? []).map(name => ({ id: name, name }));
  const personEntries = (found.data ?? []).map(person => ({ id: person.id, name: person.name, hint: person.code }));
  const pickedPeople = people.filter(person => (scope.employees ?? []).includes(person.id)).map(person => ({ id: person.id, name: person.name, hint: person.code }));

  return (
    <Modal
      title={existing ? t("Edit requirement") : t("New requirement")} onClose={onClose} closeDisabled={isSaving} maxWidth={560}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" disabled={!isValid || isSaving} onClick={() => onSave({ label: label.trim(), statement: statement.trim(), scope })}>
            {isSaving ? t("Saving…") : existing ? t("Save") : t("Create")}
          </button>
        </>
      }
    >
      <label className="field-label" htmlFor="custom-req-name">{t("Name")}</label>
      <input id="custom-req-name" className="field-input" value={label} maxLength={NAME_MAX} onChange={event => setLabel(event.target.value)} style={{ marginBottom: 12 }} />
      <label className="field-label" htmlFor="custom-req-statement">{t("What the employee confirms")}</label>
      <textarea id="custom-req-statement" className="field-input" rows={4} value={statement} maxLength={STATEMENT_MAX} onChange={event => setStatement(event.target.value)} />
      <div style={{ margin: "4px 0 14px", fontSize: 11.5, color: "var(--on-variant)" }}>
        {existing ? t("Changing the statement means everyone confirms again.") : `${statement.length}/${STATEMENT_MAX}`}
      </div>
      <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 2 }}>{t("Who it applies to")}</div>
      <p style={{ margin: "0 0 8px", fontSize: 12, color: "var(--on-variant)" }}>{t("Leave all empty to apply to everyone. A person must match every group you fill in.")}</p>
      <PickDropdown title={t("Branches")} entries={branchEntries} picked={named("branches", branchEntries)} onToggle={entry => toggle("branches", entry.id)} master={{ kind: "branch", list: optionsList }} />
      <PickDropdown title={t("Org units")} entries={unitEntries} picked={named("orgUnits", unitEntries)} onToggle={entry => toggle("orgUnits", entry.id)} master={{ kind: "orgUnit", list: optionsList }} />
      {/* These are the designations people hold today, so a new one comes with the employee who holds it. */}
      <PickDropdown title={t("Designations")} entries={designationEntries} picked={named("designations", designationEntries)} onToggle={entry => toggle("designations", entry.id)} master={{ kind: "employee", list: optionsList }} />
      <PickDropdown title={t("Specific employees")} entries={personEntries} picked={pickedPeople} onToggle={togglePerson} onSearch={setSearch} master={{ kind: "employee", list: found }} />
    </Modal>
  );
}
