"use client";

// One list of position change requests ("approvals": what HR reviews, "mine": what I raised) with its filters, sorting and pages.
// The server decides which requests are in it; the filters only narrow them. Typing waits a moment before it asks the server, and
// the list stays current while the page is open (a decision by somebody else, a notice that just arrived).

import { useCallback, useState } from "react";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useFetch } from "@/hooks/useFetch";
import { NEWEST_FIRST, NO_FILTERS, nextSort, positionChangesUrl } from "@/lib/positionChange";
import type { PositionChangeFilters, PositionChangePage, PositionChangeScope, PositionChangeSortField } from "@/types/positionChange";

export function usePositionChangeList(scope: PositionChangeScope) {
  const [filters, setFilters] = useState<PositionChangeFilters>(NO_FILTERS);
  const [sort, setSort] = useState(NEWEST_FIRST);
  const [page, setPage] = useState(1);
  const search = useDebouncedValue(filters.search);

  const list = useFetch<PositionChangePage>(positionChangesUrl(scope, { ...filters, search }, sort, page), { refreshOnReturn: true });

  // Every change of what is listed starts again at the first page.
  const setFilter = useCallback(<K extends keyof PositionChangeFilters>(key: K, value: PositionChangeFilters[K]) => {
    setFilters(previous => ({ ...previous, [key]: value }));
    setPage(1);
  }, []);
  const clearFilters = useCallback(() => { setFilters(NO_FILTERS); setPage(1); }, []);
  const sortBy = useCallback((field: PositionChangeSortField) => { setSort(current => nextSort(current, field)); setPage(1); }, []);
  const hasActiveFilters = Object.values(filters).some(value => value.trim() !== "");

  return { filters, setFilter, clearFilters, hasActiveFilters, sort, sortBy, setPage, list };
}

export type PositionChangeList = ReturnType<typeof usePositionChangeList>;
