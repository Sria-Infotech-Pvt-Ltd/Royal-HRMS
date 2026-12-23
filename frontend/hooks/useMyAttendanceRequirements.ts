"use client";

// The signed-in employee's "finish these before marking attendance" list. A failed or missing answer means nothing is shown and
// nothing is blocked here: the server checks every punch itself, so this only drives the checklist and the disabled punch buttons.
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { MyRequirement, MyRequirements } from "@/types/attendanceRequirements";

const NONE: MyRequirement[] = [];

export function useMyAttendanceRequirements() {
  const { data, loading, refetch } = useFetch<MyRequirements>(API.attendance.requirements.my);
  const items = data?.items ?? NONE;
  const todo = items.filter(item => item.mode !== "off" && !item.isMet && !item.isWaived);
  return {
    items,
    todo,
    isBlocked: Boolean(data?.isBlocked),
    hasWarning: Boolean(data?.hasWarning),
    blockingLabels: items.filter(item => item.isBlocking).map(item => item.label),
    loading,
    refetch,
  };
}
