"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoEmployeePage } from "@/types/smartGeo";

/** One page of a branch's employees (enabled or not) with their Smart Geo and phone state. No branch chosen means everyone in every branch the manager may manage. */
export function useSmartGeoEmployees(branchId: number | null, page: number, search: string, status = "") {
  const url = branchId === null ? API.smartGeo.allEmployees(page, search, status) : API.smartGeo.branchEmployees(branchId, page, search, status);
  const { data, loading, error, refetch } = useFetch<SmartGeoEmployeePage>(url);
  return { page: data, loading, error, refetch };
}
