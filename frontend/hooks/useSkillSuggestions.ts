"use client";

// Skill names to offer while HR types in Skills & Expertise: the skill master first, then names already used on employee
// records (GET /skills/suggestions/?q=). Waits for a short pause in typing before asking.

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

const PAUSE_MS = 250;

/** `isListingAll`: with nothing typed yet, offer the first names of the list instead of none. */
export function useSkillSuggestions(query: string, isEnabled: boolean, isListingAll = false): string[] {
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSettled(query.trim()), PAUSE_MS);
    return () => clearTimeout(timer);
  }, [query]);
  const url = isEnabled && (settled || isListingAll) ? `${API.employees.skillSuggestions}?q=${encodeURIComponent(settled)}` : null;
  const { data } = useFetch<{ results: string[] }>(url, { cache: true });
  return url ? data?.results ?? [] : [];
}
