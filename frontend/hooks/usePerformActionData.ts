"use client";

// What the "Perform an action" modal needs to know about the employee and the company: their current record and history,
// who may be their dotted-line manager, the Company Codes and the separation types, each turned into the option lists the fields render.

import { useMemo } from "react";
import { optionLabel } from "@/components/approvals/approverLabels";
import { useApproverOptions } from "@/hooks/useApproverOptions";
import { useEmploymentLookups } from "@/hooks/useEmploymentLookups";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { Employee, FieldOption } from "@/app/dashboard/employees/_data";
import type {
  ActionHistoryRow, ActionType, EmployeeDetailSnapshot,
} from "@/app/dashboard/employees/_components/PerformActionFields/types";

interface SeparationTypeOption { value: string; label: string; reason_applicable: boolean; notice_period_applicable: boolean }

const toOption = (option: { value: string; label: string }): FieldOption => ({ value: option.value, label: option.label });

export function usePerformActionData(employee: Employee, actionType: ActionType | "") {
  const { data: detail } = useFetch<EmployeeDetailSnapshot>(API.employees.detail(employee.code));
  const { data: history } = useFetch<ActionHistoryRow[]>(API.employees.actionHistory(employee.code));
  const managerList = useApproverOptions("dotted_line", employee.code);
  const { options: people } = managerList;
  const { data: separationTypes } = useFetch<SeparationTypeOption[]>(actionType === "separation" ? API.separation.types : null);

  const { lists, stateOf } = useEmploymentLookups();
  const branchOptions = useMemo<FieldOption[]>(
    () => lists.branches.map(({ branch_name, branch_code }) => ({ value: branch_name, label: branch_code ? `${branch_name} (${branch_code})` : branch_name })), [lists.branches],
  );
  const managerOptions = useMemo<FieldOption[]>(
    () => people.map(person => ({ value: person.id, label: optionLabel(person) })), [people],
  );
  const separationTypeOptions = useMemo<FieldOption[]>(() => (separationTypes ?? []).map(toOption), [separationTypes]);

  return {
    detail, currentRecord: history?.find(row => row.is_current) ?? null,
    managerOptions, separationTypeOptions, managerList, branchOptions, branchList: stateOf("branches"),
  };
}
