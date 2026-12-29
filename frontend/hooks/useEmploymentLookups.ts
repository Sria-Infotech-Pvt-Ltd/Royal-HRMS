"use client";

// Dropdown data for the Edit record > Employment section: positions, people and the policy lists. Every call is
// independent, so one failing lookup leaves only its own dropdown empty. Cached for the session like EmploymentStep.

import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { rowsOf } from "@/lib/listResponse";
import { createLookupSource, useLookupSet } from "@/hooks/useLookupSet";

export interface PositionOption { id: string; title: string; org_unit_name: string; grade: string; job_template_name: string | null; is_active: boolean }
/** `id` is the display employee code; `uuid` is the real primary key — the one the API expects for manager fields. */
export interface PersonOption { id: string; uuid?: string; full_name: string; employee_id: string; work_location?: string }
export interface NamedOption { id: string; name: string }
export interface StructureOption extends NamedOption { is_default?: boolean; is_active?: boolean }

export interface BranchOption { id: number; branch_name: string; branch_code?: string }

// The branch list endpoint caps page_size at 50; only active branches may be assigned to an employee.
const BRANCH_PARAMS = { page_size: 50, status: "active" };

export interface EmploymentLookups {
  branches: BranchOption[];
  positions: PositionOption[];
  people: PersonOption[];
  weeklyPolicies: NamedOption[];
  shiftPolicies: NamedOption[];
  structures: StructureOption[];
}

type Paged<T> = { data: { results?: T[] } };
const pagedRows = <T,>(url: string, params: Record<string, string | number> = { page_size: 200 }): Promise<T[]> =>
  clientApi.get<Paged<T>>(url, { params }).then(response => response.data.data.results ?? []);

const LOOKUPS = createLookupSource<EmploymentLookups>(
  { branches: [], positions: [], people: [], weeklyPolicies: [], shiftPolicies: [], structures: [] },
  {
    branches: () => pagedRows(API.employees.branches, BRANCH_PARAMS),
    positions: () => pagedRows<PositionOption>(API.orgStructure.positions.list).then(rows => rows.filter(position => position.is_active)),
    people: () => pagedRows(API.employees.list),
    weeklyPolicies: () => pagedRows(API.attendance.weeklyDayPolicies),
    shiftPolicies: () => pagedRows(API.attendance.workingHoursPolicies),
    structures: () => clientApi.get<{ data: unknown }>(API.payroll.structures)
      .then(response => rowsOf<StructureOption>(response.data.data).filter(structure => structure.is_active !== false)),
  },
);

/** The lists, and `stateOf(list)`: whether that one list is loading or failed, and how to load it again. */
export function useEmploymentLookups() {
  return useLookupSet(LOOKUPS);
}
