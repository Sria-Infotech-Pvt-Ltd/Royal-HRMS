"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoBranchList } from "@/types/smartGeo";

/** The branches this manager may switch Smart Geo on in, with whether each has a usable geofence and how many are already on. */
export function useSmartGeoBranches() {
  const { data, loading, error, status, refetch, refetchQuietly } = useFetch<SmartGeoBranchList>(API.smartGeo.branches);
  return { branches: data?.branches ?? [], loading, error, status, refetch, refetchQuietly };
}
