"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { BlockedAttempt, RequirementPage } from "@/types/attendanceRequirements";

/** One page of the punches people tried while attendance was paused for them. */
export function useBlockedAttempts(page: number) {
  const { data, loading, error } = useFetch<RequirementPage<BlockedAttempt>>(API.attendance.requirements.blockedAttempts(page));
  return { page: data, loading, error };
}
