"use client";

// The people the signed-in person may request a position change for (a reporting manager's team). The server decides who is in it, by
// the same rule as the Change position button on the employee record.

import { useCallback, useState } from "react";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useFetch } from "@/hooks/useFetch";
import { positionChangeTeamUrl } from "@/lib/positionChange";
import type { PositionChangeTeamPage } from "@/types/positionChange";

/** Nothing is asked while `isShown` is false (the list HR reviews has no team above it). */
export function usePositionChangeTeam(isShown: boolean) {
  const [search, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const typed = useDebouncedValue(search);
  const list = useFetch<PositionChangeTeamPage>(isShown ? positionChangeTeamUrl(typed, page) : null, { refreshOnReturn: true });
  const setSearch = useCallback((text: string) => { setSearchText(text); setPage(1); }, []);
  return { search, setSearch, setPage, list };
}

export type PositionChangeTeam = ReturnType<typeof usePositionChangeTeam>;
