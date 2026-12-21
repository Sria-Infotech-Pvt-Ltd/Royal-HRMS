"use client";

// The filters the Overview cards and the Review queue share: cycle, branch, department, employee type and a search.
// Every option comes from the server (the cycles with appraisals, the branches, and the departments and employee types
// present among the appraisals the user may see).

import { useT } from "@/hooks/useI18n";
import { hasActiveFilters } from "@/lib/performanceHub";
import type { CycleChoice, HubFilters } from "@/types/performanceHub";

interface Props {
  filters: HubFilters;
  cycles: CycleChoice[];
  branches: { id: number; branch_name: string }[];
  departments: string[];
  employeeTypes: string[];
  showSearch?: boolean;
  onChange: (patch: Partial<HubFilters>) => void;
  onClear: () => void;
}

export default function HubFilterBar({ filters, cycles, branches, departments, employeeTypes, showSearch = false, onChange, onClear }: Props) {
  const t = useT();
  return (
    <div className="card cand-toolbar">
      <div className="cand-toolbar-row perf-filters">
        {showSearch && (
          <div className="cand-search">
            <i className="ti ti-search" aria-hidden="true" />
            <input type="search" className="field-input" placeholder={t("Search by employee, code or manager")} aria-label={t("Search appraisals")}
              value={filters.search} maxLength={100} onChange={event => onChange({ search: event.target.value })} suppressHydrationWarning />
          </div>
        )}
        <label className="cand-select">
          <span className="sr-only">{t("Cycle")}</span>
          <select className="field-input field-select" value={filters.cycle} onChange={event => onChange({ cycle: event.target.value })}>
            <option value="">{t("All active cycles")}</option>
            {cycles.map(cycle => <option key={cycle.id} value={cycle.id}>{cycle.status === "closed" ? t("{name} (closed)", { name: cycle.name }) : cycle.name}</option>)}
          </select>
        </label>
        <label className="cand-select">
          <span className="sr-only">{t("Branch")}</span>
          <select className="field-input field-select" value={filters.branch} onChange={event => onChange({ branch: event.target.value })}>
            <option value="">{t("All branches")}</option>
            {branches.map(branch => <option key={branch.id} value={String(branch.id)}>{branch.branch_name}</option>)}
          </select>
        </label>
        <label className="cand-select">
          <span className="sr-only">{t("Department")}</span>
          <select className="field-input field-select" value={filters.department} onChange={event => onChange({ department: event.target.value })}>
            <option value="">{t("All departments")}</option>
            {departments.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label className="cand-select">
          <span className="sr-only">{t("Employee type")}</span>
          <select className="field-input field-select" value={filters.employee_type} onChange={event => onChange({ employee_type: event.target.value })}>
            <option value="">{t("All employee types")}</option>
            {employeeTypes.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        {hasActiveFilters(filters) && <button type="button" className="btn-link" onClick={onClear}>{t("Clear all")}</button>}
      </div>
    </div>
  );
}
