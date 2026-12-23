"use client";

// Saves the primary and secondary skills on an employee record (PUT /employees/<uuid>/skills/ replaces both lists). Employees
// may save their own without approval; the server refuses anyone else without employees.edit.

import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import { useT } from "@/hooks/useI18n";
import type { EmployeeSkillLists } from "@/types/employeeSkill";

export function useSaveSkills() {
  const t = useT();
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** The lists as the server saved them, or null when it refused (see `error`). */
  async function save(employeeUuid: string, lists: EmployeeSkillLists): Promise<EmployeeSkillLists | null> {
    setIsSaving(true);
    setError(null);
    try {
      const { data } = await clientApi.put<{ data: EmployeeSkillLists }>(API.employees.skills(employeeUuid), lists);
      return data.data;
    } catch (err: unknown) {
      setError(parseApiError(err, t("Failed to save the skills.")).message);
      return null;
    } finally {
      setIsSaving(false);
    }
  }

  return { save, isSaving, error, clearError: () => setError(null) };
}
