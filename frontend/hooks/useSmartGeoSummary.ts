"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoSummary } from "@/types/smartGeo";

/** How far the roll-out has got: for one branch, or (no branch chosen) for every branch the manager may manage. */
export function useSmartGeoSummary(branchId: number | null) {
  const { data, loading, error, refetch } = useFetch<SmartGeoSummary>(branchId === null ? API.smartGeo.summary : API.smartGeo.branchSummary(branchId));
  return { summary: data, loading, error, refetch };
}
