"use client";

import { useMemo } from "react";
import { useFetch, type UseFetchOptions } from "@/hooks/useFetch";
import { rowsOf } from "@/lib/listResponse";

/** A list of master records for a dropdown: its rows, and how the list is doing (hand that to MasterDataHint or SearchableSelect). */
export function useMasterList<T>(url: string | null, options?: UseFetchOptions) {
  const list = useFetch<unknown>(url, options);
  const rows = useMemo(() => rowsOf<T>(list.data), [list.data]);
  return { rows, list };
}
