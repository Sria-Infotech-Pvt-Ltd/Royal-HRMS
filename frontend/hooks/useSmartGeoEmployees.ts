"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoEmployeePage } from "@/types/smartGeo";

/** One page of a branch's employees (enabled or not) with their Smart Geo and phone state. No branch chosen yet: nothing is fetched. */
export function useSmartGeoEmployees(branchId: number | null, page: number, search: string) {
  const url = branchId === null ? null : API.smartGeo.branchEmployees(branchId, page, search);
  const { data, loading, error, refetch } = useFetch<SmartGeoEmployeePage>(url);
  return { page: data, loading, error, refetch };
}
