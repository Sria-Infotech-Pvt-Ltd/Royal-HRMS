"use client";

// Skill names to offer in a skill box (GET /skills/suggestions/): the ones usual in the person's job title first, then what goes well
// with the skills already chosen, the skill master and names already used on employee records. With nothing typed yet it lists the
// first of them. Waits for a short pause in typing before asking.

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

const PAUSE_MS = 250;
const MAX_CHOSEN_LENGTH = 1500;   // keeps the address of the request short, however many skills somebody has

interface Options {
  /** False while the box is closed: nothing is asked then. */
  isEnabled: boolean;
  /** "" when it is not known. */
  jobTitle?: string;
  /** Skills already chosen, in either list: not offered again. */
  chosen?: string[];
}

function requestUrl(query: string, jobTitle: string, chosen: string[]): string {
  const params = new URLSearchParams({ q: query });
  if (jobTitle.trim()) params.set("role", jobTitle.trim());
  let length = 0;
  for (const skill of chosen) {
    length += skill.length;
    if (length > MAX_CHOSEN_LENGTH) break;
    params.append("having", skill);
  }
  return `${API.employees.skillSuggestions}?${params}`;
}

export function useSkillSuggestions(query: string, { isEnabled, jobTitle = "", chosen = [] }: Options): string[] {
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSettled(query.trim()), PAUSE_MS);
    return () => clearTimeout(timer);
  }, [query]);
  const url = isEnabled ? requestUrl(settled, jobTitle, chosen) : null;
  const { data } = useFetch<{ results: string[] }>(url, { cache: true });
  return url ? data?.results ?? [] : [];
}
