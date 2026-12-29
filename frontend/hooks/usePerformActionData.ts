"use client";

// What the "Perform an action" modal needs to know about the employee and the company: their current record and history,
// managers in their branch and the separation types, each turned into the option lists the fields render.

import { useMemo } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { Employee, FieldOption } from "@/app/dashboard/employees/_data";
import type {
  ActionHistoryRow, ActionType, EmployeeDetailSnapshot,
} from "@/app/dashboard/employees/_components/PerformActionFields/types";

interface SeparationTypeOption { value: string; label: string; reason_applicable: boolean; notice_period_applicable: boolean }
interface ManagerOption { id: string; employee_id: string; full_name: string }

const toOption = (option: { value: string; label: string }): FieldOption => ({ value: option.value, label: option.label });

export function usePerformActionData(employee: Employee, actionType: ActionType | "") {
  const { data: detail } = useFetch<EmployeeDetailSnapshot>(API.employees.detail(employee.code));
  const { data: history } = useFetch<ActionHistoryRow[]>(API.employees.actionHistory(employee.code));
  const managerList = useFetch<ManagerOption[]>(
    employee.location ? `${API.employees.managerList}?branch=${encodeURIComponent(employee.location)}` : null,
  );
  const { data: managers } = managerList;
  const { data: separationTypes } = useFetch<SeparationTypeOption[]>(actionType === "separation" ? API.separation.types : null);

  const managerOptions = useMemo<FieldOption[]>(
    () => (managers ?? []).filter(manager => manager.id !== detail?.uuid).map(manager => ({ value: manager.id, label: manager.full_name })),
    [managers, detail?.uuid],
  );
  const separationTypeOptions = useMemo<FieldOption[]>(() => (separationTypes ?? []).map(toOption), [separationTypes]);

  return {
    detail, currentRecord: history?.find(row => row.is_current) ?? null,
    managerOptions, separationTypeOptions, managerList,
  };
}
