"use client";

// Asks the server whether the signed-in person may request a position change for this employee, and whether one is already on its way.

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { PositionChangeState } from "@/types/positionChange";

export function usePositionChangeState(employeeCode: string) {
  return useFetch<PositionChangeState>(employeeCode ? API.employees.positionChange(employeeCode) : null);
}
