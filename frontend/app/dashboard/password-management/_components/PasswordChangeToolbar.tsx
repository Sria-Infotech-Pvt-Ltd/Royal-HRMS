"use client";

// Filters for Admin Changed Employee Passwords, in the directory's `.toolbar` style: one search box for the employee's name or
// ID, then company code, department and employee type. The choices come with the list: the company codes and departments of the
// employees the viewer may manage, and the configured employment types. All filters apply together.

import { useT } from "@/hooks/useI18n";
import { UNASSIGNED_EMPLOYMENT_TYPE } from "@/lib/employmentType";
import type { EmployeePasswordChoices, EmployeePasswordFilters } from "@/types/passwordManagement";

interface Props {
  filters: EmployeePasswordFilters;
  /** Null until the first page has loaded. */
  choices: EmployeePasswordChoices | null;
  isSearching: boolean;
  onChange: (key: keyof EmployeePasswordFilters, value: string) => void;
  hasActiveFilters: boolean;
  onClear: () => void;
}

export default function PasswordChangeToolbar({ filters, choices, isSearching, onChange, hasActiveFilters, onClear }: Props) {
  const t = useT();
  return (
    <div className="toolbar" aria-busy={isSearching}>
      <div className="search">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" />
        </svg>
        <input type="search" placeholder={t("Search by employee name or ID")} aria-label={t("Search by employee name or ID")}
          value={filters.search} onChange={event => onChange("search", event.target.value)} autoComplete="off" />
      </div>
      <select className="sel" value={filters.branch} aria-label={t("Branch / Company Code")}
        onChange={event => onChange("branch", event.target.value)}>
        <option value="">{t("All company codes")}</option>
        {choices?.branches.map(name => <option key={name} value={name}>{name}</option>)}
      </select>
      <select className="sel" value={filters.department} aria-label={t("Department")}
        onChange={event => onChange("department", event.target.value)}>
        <option value="">{t("All Departments")}</option>
        {choices?.departments.map(name => <option key={name} value={name}>{name}</option>)}
      </select>
      <select className="sel" value={filters.employee_type} aria-label={t("Employee Type")}
        onChange={event => onChange("employee_type", event.target.value)}>
        <option value="">{t("All Employee Types")}</option>
        {choices?.employee_types.map(type => <option key={type} value={type}>{t(type)}</option>)}
        <option value={UNASSIGNED_EMPLOYMENT_TYPE}>{t("Not assigned")}</option>
      </select>
      {hasActiveFilters && <button className="rvbtn ghost" type="button" onClick={onClear}>{t("Clear filters")}</button>}
    </div>
  );
}
