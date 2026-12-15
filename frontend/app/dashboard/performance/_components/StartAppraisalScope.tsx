"use client";

// The "who" part of Start appraisal: everyone, some branches (ticked from the real list), or people picked by name.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import EmployeePickerField from "@/app/dashboard/separation/_components/EmployeePickerField";
import type { StartPerson } from "@/hooks/useStartAppraisal";
import type { StartAppraisalPreview, StartScopeMode } from "@/types/performanceHub";

interface Props {
  mode: StartScopeMode;
  onMode: (mode: StartScopeMode) => void;
  branchOptions: StartAppraisalPreview["branches"];
  branches: string[];
  onToggleBranch: (name: string) => void;
  people: StartPerson[];
  onAddPerson: (person: StartPerson) => void;
  onRemovePerson: (uuid: string) => void;
}

const MODES: { key: StartScopeMode; label: string; icon: string }[] = [
  { key: "all", label: "Everyone", icon: "ti-users" },
  { key: "branch", label: "By branch", icon: "ti-building" },
  { key: "employees", label: "Chosen employees", icon: "ti-user-check" },
];

export default function StartAppraisalScope({ mode, onMode, branchOptions, branches, onToggleBranch, people, onAddPerson, onRemovePerson }: Props) {
  const t = useT();
  const [pickerKey, setPickerKey] = useState(0);   // a new key empties the search box after each pick
  return (
    <div className="mb-16">
      <div role="radiogroup" aria-label={t("Who to start appraisals for")} style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        {MODES.map(item => (
          <button key={item.key} type="button" role="radio" aria-checked={mode === item.key} className={`btn btn-sm ${mode === item.key ? "btn-filled" : "btn-ghost"}`} onClick={() => onMode(item.key)}>
            <i className={`ti ${item.icon}`} /> {t(item.label)}
          </button>
        ))}
      </div>
      {mode === "branch" && (
        <div style={{ display: "grid", gap: 6 }}>
          {branchOptions.length === 0 && <span className="perf-muted">{t("No branches found.")}</span>}
          {branchOptions.map(branch => (
            <label key={branch.name} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
              <input type="checkbox" checked={branches.includes(branch.name)} onChange={() => onToggleBranch(branch.name)} />
              {branch.name} <span className="perf-muted">({branch.count})</span>
            </label>
          ))}
        </div>
      )}
      {mode === "employees" && (
        <>
          <EmployeePickerField key={pickerKey} value={null} placeholder={t("Search an employee to add…")}
            onChange={picked => { if (picked) { onAddPerson({ uuid: picked.uuid, name: picked.name, code: picked.code }); setPickerKey(key => key + 1); } }} />
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
            {people.map(person => (
              <span key={person.uuid} className="badge badge-neutral" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                {person.name} · {person.code}
                <button type="button" className="btn-link" aria-label={t("Remove {name}", { name: person.name })} onClick={() => onRemovePerson(person.uuid)}><i className="ti ti-x" /></button>
              </span>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
