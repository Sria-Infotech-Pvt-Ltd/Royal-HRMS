"use client";

// Employees whose recent punches need a look (repeated refusals, lockouts, borderline face results, a new device,
// an impossible location jump) - backend services_face_anomalies, scoped like Face ID reviews.
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { PaginatedFaceAnomalies } from "@/types/faceRegistration";

export function useFaceAnomalies(days: number, isEnabled: boolean) {
  const { data, loading, error } = useFetch<PaginatedFaceAnomalies>(isEnabled ? API.attendance.faceAnomalies(days) : null);
  return { anomalies: data?.results ?? [], total: data?.count ?? 0, isLoading: loading, error };
}
