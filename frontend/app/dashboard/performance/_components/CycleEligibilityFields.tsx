"use client";

// Who a new cycle applies to. Every dimension left empty means "everyone"; the server only ever includes employees in
// the user's scope, and the eligibility preview shows the result before anything is launched.

import { useState } from "react";
import EmployeePickerField, { type PickedEmployee } from "@/app/dashboard/separation/_components/EmployeePickerField";
import MasterDataHint, { type MasterListState } from "@/components/masterData/MasterDataHint";
import { useT } from "@/hooks/useI18n";
import { toggled, type CycleForm } from "@/lib/appraisalCycleForm";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";

interface Props {
  form: CycleForm;
  branches: { id: number; branch_name: string }[];
  branchList: MasterListState;
  departmentSuggestions: string[];
  onChange: (patch: Partial<CycleForm>) => void;
}

export default function CycleEligibilityFields({ form, branches, branchList, departmentSuggestions, onChange }: Props) {
  const t = useT();
  const [picked, setPicked] = useState<PickedEmployee | null>(null);
  const addPerson = (person: PickedEmployee | null) => {
    setPicked(null);
    if (!person?.uuid || form.selected.some(entry => entry.uuid === person.uuid)) return;
    onChange({ selected: [...form.selected, { uuid: person.uuid, name: person.name, code: person.code }] });
  };

  return (
    <fieldset className="perf-fieldset">
      <legend className="field-label">{t("Who is eligible (leave a group empty to include everyone)")}</legend>
      <div className="field-group mb-16">
        <span className="field-label">{t("Branches")}</span>
        <div className="perf-checks">
          {branches.map(branch => (
            <label key={branch.id} className="perf-check-inline">
              <input type="checkbox" checked={form.branches.includes(branch.id)} onChange={() => onChange({ branches: toggled(form.branches, branch.id) })} /> {branch.branch_name}
            </label>
          ))}
        </div>
        <MasterDataHint kind="branch" count={branches.length} list={branchList} />
      </div>
      <div className="field-group mb-16">
        <label className="field-label" htmlFor="cycleDepartments">{t("Departments (separate with commas)")}</label>
        <input id="cycleDepartments" className="field-input" list="cycleDepartmentList" value={form.departments} maxLength={1000} onChange={event => onChange({ departments: event.target.value })} />
        <datalist id="cycleDepartmentList">{departmentSuggestions.map(name => <option key={name} value={name} />)}</datalist>
      </div>
      <div className="field-group mb-16">
        <span className="field-label">{t("Employee types")}</span>
        <div className="perf-checks">
          {EMPLOYMENT_TYPES.map(type => (
            <label key={type} className="perf-check-inline">
              <input type="checkbox" checked={form.employee_types.includes(type)} onChange={() => onChange({ employee_types: toggled(form.employee_types, type) })} /> {t(type)}
            </label>
          ))}
        </div>
      </div>
      <div className="form-row cols-2">
        <div className="field-group mb-16">
          <label className="field-label" htmlFor="cycleService">{t("Minimum service (days)")}</label>
          <input id="cycleService" className="field-input" inputMode="numeric" value={form.min_service_days} onChange={event => onChange({ min_service_days: event.target.value.replace(/\D/g, "").slice(0, 4) })} />
        </div>
        <div className="field-group mb-16">
          <span className="field-label">{t("Only these employees (optional)")}</span>
          <EmployeePickerField value={picked} onChange={addPerson} />
        </div>
      </div>
      {form.selected.length > 0 && (
        <div className="cand-chips">
          {form.selected.map(person => (
            <span key={person.uuid} className="cand-chip">{person.name} · {person.code}
              <button type="button" aria-label={t("Remove {name}", { name: person.name })} onClick={() => onChange({ selected: form.selected.filter(entry => entry.uuid !== person.uuid) })}><i className="ti ti-x" aria-hidden="true" /></button>
            </span>
          ))}
        </div>
      )}
    </fieldset>
  );
}
