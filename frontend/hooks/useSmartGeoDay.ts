"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoDay, SmartGeoMyConfig } from "@/types/smartGeo";

/** One employee's day for a manager (times in and out, every period). Pass null for the employee to fetch nothing. */
export function useEmployeeSmartGeoDay(employeeId: string | null, date: string) {
  const { data, loading, error, refetch } = useFetch<SmartGeoDay>(employeeId ? API.smartGeo.employeeDay(employeeId, date) : null);
  return { day: data, loading, error, refetch };
}

/** The signed-in employee's own day. `isEnabled` is false (and nothing is fetched for the day) when Smart Geo is not on for them. */
export function useMySmartGeoDay(date: string) {
  const config = useFetch<SmartGeoMyConfig>(API.smartGeo.myConfig);
  const isEnabled = config.data?.feature === "ENABLED";
  const { data, loading, error, refetch } = useFetch<SmartGeoDay>(isEnabled ? API.smartGeo.myDay(date) : null);
  return { isEnabled, isCheckingConfig: config.loading, day: data, loading, error, refetch };
}
