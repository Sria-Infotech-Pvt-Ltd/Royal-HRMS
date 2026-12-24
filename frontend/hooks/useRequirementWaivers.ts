"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { RequirementPage, RequirementWaiver, WaiverStatusFilter } from "@/types/attendanceRequirements";

/** One page of the waivers HR has given (only the running ones, or all including ended and undone). */
export function useRequirementWaivers(page: number, status: WaiverStatusFilter) {
  const { data, loading, error } = useFetch<RequirementPage<RequirementWaiver>>(API.attendance.requirements.waiverList(page, status));
  return { page: data, loading, error };
}
