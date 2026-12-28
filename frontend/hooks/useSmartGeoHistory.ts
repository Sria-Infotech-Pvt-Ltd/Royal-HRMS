"use client";

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoMyConfig } from "@/types/smartGeo";
import type { SmartGeoHistoryDay, SmartGeoHistoryMonth } from "@/types/smartGeoHistory";

/** The signed-in employee's Smart Geo history. Nothing is fetched (and `isEnabled` is false) when Smart Geo is not on for them. */
export function useMySmartGeoHistoryMonth(year: number, month: number) {
  const config = useFetch<SmartGeoMyConfig>(API.smartGeo.myConfig);
  const isEnabled = config.data?.feature === "ENABLED";
  const { data, loading, error, refetch } = useFetch<SmartGeoHistoryMonth>(isEnabled ? API.smartGeo.myHistoryMonth(year, month) : null);
  return { isEnabled, month: data, loading, error, refetch };
}

/** One day of the history with every arrival, departure and break. Pass null to fetch nothing. */
export function useMySmartGeoHistoryDay(date: string | null) {
  const { data, loading, error, refetch } = useFetch<SmartGeoHistoryDay>(date ? API.smartGeo.myHistoryDay(date) : null);
  return { day: data, loading, error, refetch };
}
