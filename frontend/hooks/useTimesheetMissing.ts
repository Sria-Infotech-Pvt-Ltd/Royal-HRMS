"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { TimesheetMissingPage } from "@/types/timesheet";

/** The people in the signed-in manager's scope who have not handed in the timesheet for `week` (the Monday). */
export function useTimesheetMissing(week: string, pageNumber: number) {
  const { data, loading, error, refetch } = useFetch<TimesheetMissingPage>(API.attendance.timesheets.teamMissing(week, pageNumber), { refreshOnReturn: true });
  return { page: data, loading, error, refetch };
}
