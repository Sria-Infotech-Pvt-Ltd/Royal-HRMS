"use client";

// The employee's skills compared with their role, and whether the signed-in person may change them. `employeeUuid` is empty until the
// record has loaded.

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { EmployeeSkillListsResponse, SkillNeeds } from "@/types/employeeSkill";

interface SkillNeedsState {
  needs: SkillNeeds | null;
  /** The person themself, or HR within their branch: the server decides, and checks again on saving. */
  canEdit: boolean;
  refresh: () => void;
}

export function useSkillNeeds(employeeUuid: string): SkillNeedsState {
  const { data, refetchQuietly } = useFetch<EmployeeSkillListsResponse>(employeeUuid ? API.employees.skills(employeeUuid) : null);
  return { needs: data?.role ?? null, canEdit: data?.can_edit ?? false, refresh: refetchQuietly };
}
