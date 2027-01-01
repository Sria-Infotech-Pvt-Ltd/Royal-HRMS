// The directory toolbar's own filters, to and from the names the API gives them (a saved view keeps the API's names).

import { filterQueryParams, ONBOARDED_FILTER, STAGE_FILTER_PREFIX } from "@/lib/employeeLifecycle";
import type { AccountAccessFilter } from "@/types/accountAccess";
import type { DirectoryToolbar } from "@/types/employeeDirectory";
import type { EmployeeStatusFilter } from "@/app/dashboard/employees/_data";

export interface ToolbarFilters {
  branch: string;
  dept: string;
  status: "all" | EmployeeStatusFilter;
  /** "all", an employment type (Permanent, Contract...) or "unassigned". */
  employmentType: string;
  /** Sign-in access (Enabled / Disabled), separate from the employment status. */
  accountAccess: AccountAccessFilter;
}

/** The Status dropdown. */
export const STATUS_FILTERS: { value: "all" | EmployeeStatusFilter; label: string }[] = [
  { value: "all",            label: "All Statuses"   },
  { value: "active",         label: "Active"         },
  { value: "onboarding",     label: "Onboarding"     },
  { value: "onboarding_submitted", label: "Onboarding submitted or completed" },
  { value: "probation",      label: "Probation"      },
  { value: "notice_period",  label: "Notice Period"  },
  { value: "inactive",       label: "Exited"         },
  { value: "stage:pre_joining", label: "Pre-Joining" },
  { value: "stage:unknown",     label: "Joining date missing" },
  { value: "stage:terminated",  label: "Terminated" },
];

export const NO_TOOLBAR_FILTERS: ToolbarFilters = { branch: "all", dept: "all", status: "all", employmentType: "all", accountAccess: "all" };

export function toolbarParams(filters: ToolbarFilters, search = ""): DirectoryToolbar {
  return {
    ...(search ? { search } : {}),
    ...(filters.branch !== "all" ? { branch: filters.branch } : {}),
    ...(filters.dept !== "all" ? { department: filters.dept } : {}),
    ...(filters.employmentType !== "all" ? { employee_type: filters.employmentType } : {}),
    ...(filters.accountAccess !== "all" ? { account_access: filters.accountAccess } : {}),
    ...filterQueryParams(filters.status),
  };
}

function statusFilter(toolbar: DirectoryToolbar): string {
  if (toolbar.onboarding_stage) return ONBOARDED_FILTER;
  if (toolbar.employment_stage) return `${STAGE_FILTER_PREFIX}${toolbar.employment_stage}`;
  return toolbar.status || "all";
}

export function toolbarFilters(toolbar: DirectoryToolbar): ToolbarFilters {
  return {
    branch: toolbar.branch || "all",
    dept: toolbar.department || "all",
    employmentType: toolbar.employee_type || "all",
    // Both came out of toolbarParams() above, so they are values the two dropdowns offer; the server refuses any other.
    status: statusFilter(toolbar) as ToolbarFilters["status"],
    accountAccess: (toolbar.account_access || "all") as AccountAccessFilter,
  };
}
