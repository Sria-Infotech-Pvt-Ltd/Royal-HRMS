"use client";

// The directory's filter bar, laid out as the reference's `.toolbar`: search, Department, Employee Type, Location,
// Status, Account Status (sign-in access, not employment), then "Clear filters" (and Bulk Import for those who can hire) on the right. Every control filters the
// server-side list (all of them together); scope is enforced by the API regardless of what is shown here.

import BranchFilterSelect from "@/components/BranchFilterSelect";
import { useT } from "@/hooks/useI18n";
import { EMPLOYMENT_TYPES, UNASSIGNED_EMPLOYMENT_TYPE } from "@/lib/employmentType";
import type { EmployeeStatusFilter } from "../_data";
import type { AccountAccessFilter } from "@/types/accountAccess";

const ACCOUNT_ACCESS_OPTIONS: { value: AccountAccessFilter; label: string }[] = [
  { value: "all", label: "All Accounts" },
  { value: "enabled", label: "Enabled Accounts" },
  { value: "disabled", label: "Disabled Accounts" },
];

interface StatusFilterOption { value: "all" | EmployeeStatusFilter; label: string }

interface Props {
  search: string;
  onSearchChange: (value: string) => void;
  onSearchSubmit: () => void;
  searching: boolean;
  branch: string;
  branchOptions: string[];
  onBranchChange: (value: string) => void;
  isAdmin: boolean;
  userBranch: string;
  dept: string;
  deptOptions: string[];
  onDeptChange: (value: string) => void;
  /** "all", one of EMPLOYMENT_TYPES, or UNASSIGNED_EMPLOYMENT_TYPE. */
  employmentType: string;
  onEmploymentTypeChange: (value: string) => void;
  status: "all" | EmployeeStatusFilter;
  statusFilters: StatusFilterOption[];
  onStatusChange: (value: "all" | EmployeeStatusFilter) => void;
  /** Sign-in access: everyone, enabled or disabled accounts. */
  accountAccess: AccountAccessFilter;
  onAccountAccessChange: (value: AccountAccessFilter) => void;
  hasActiveFilters: boolean;
  onClearFilters: () => void;
  canImport: boolean;
  onBulkImport: () => void;
}

export default function EmployeeToolbar({
  search, onSearchChange, onSearchSubmit, searching, branch, branchOptions, onBranchChange, isAdmin, userBranch,
  dept, deptOptions, onDeptChange, employmentType, onEmploymentTypeChange, status, statusFilters, onStatusChange,
  accountAccess, onAccountAccessChange, hasActiveFilters, onClearFilters, canImport, onBulkImport,
}: Props) {
  const t = useT();
  return (
    <div className="toolbar">
      <div className="search">
        {searching ? (
          <i className="ti ti-loader-2 animate-spin" aria-hidden="true" style={{ fontSize: 16 }} />
        ) : (
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" />
          </svg>
        )}
        <input
          placeholder={t("Search by name, ID or email")}
          aria-label={t("Search employees by name, ID or email. Results update as you type; press Enter to search now.")}
          value={search}
          onChange={event => onSearchChange(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter") {
              event.preventDefault();
              onSearchSubmit();
            }
          }}
          suppressHydrationWarning
        />
        {searching && <span className="sr-only" role="status" aria-live="polite">{t("Searching employees")}</span>}
      </div>

      <select className="sel" value={dept} onChange={event => onDeptChange(event.target.value)} aria-label={t("Department")} suppressHydrationWarning>
        <option value="all">{t("All Departments")}</option>
        {deptOptions.map(name => <option key={name} value={name}>{name}</option>)}
      </select>

      {/* Employment type, not status: an employee can be Contract and Active, or Permanent and on probation. */}
      <select className="sel" value={employmentType} onChange={event => onEmploymentTypeChange(event.target.value)} aria-label={t("Employee Type")} suppressHydrationWarning>
        <option value="all">{t("All Employee Types")}</option>
        {EMPLOYMENT_TYPES.map(type => <option key={type} value={type}>{t(type)}</option>)}
        <option value={UNASSIGNED_EMPLOYMENT_TYPE}>{t("Not assigned")}</option>
      </select>

      {/* Location — locked to the user's own branch for anyone but system_admin; the backend already
          enforces this, this just keeps the UI honest about it. */}
      <BranchFilterSelect
        branches={branchOptions.map((name, index) => ({ id: index, branch_name: name }))}
        value={branch === "all" ? "" : branch}
        onChange={value => onBranchChange(value || "all")}
        locked={!isAdmin}
        lockedBranchName={userBranch}
        variant="reference"
      />

      <select
        className="sel" value={status} aria-label={t("Status")} suppressHydrationWarning
        onChange={event => onStatusChange(event.target.value as "all" | EmployeeStatusFilter)}
      >
        {statusFilters.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
      </select>

      {/* Sign-in access, not employment: an Active employee can have a Disabled account. */}
      <select
        className="sel" value={accountAccess} aria-label={t("Account Status")} suppressHydrationWarning
        onChange={event => onAccountAccessChange(event.target.value as AccountAccessFilter)}
      >
        {ACCOUNT_ACCESS_OPTIONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
      </select>

      <span className="spacer" />

      {hasActiveFilters && (
        <button className="rvbtn ghost" type="button" onClick={onClearFilters} suppressHydrationWarning>{t("Clear filters")}</button>
      )}
      {canImport && (
        <button className="rvbtn" type="button" onClick={onBulkImport} title={t("Bulk import employees from a spreadsheet")} suppressHydrationWarning>
          <i className="ti ti-file-upload" style={{ fontSize: 14 }} /> {t("Bulk Import")}
        </button>
      )}
    </div>
  );
}
