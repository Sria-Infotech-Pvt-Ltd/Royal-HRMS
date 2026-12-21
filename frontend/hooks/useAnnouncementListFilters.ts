"use client";

// The Announcements feed filters (category, search, sort, pinned only) and page number. Any change goes back to page 1; the
// search box is debounced so the list follows a moment after typing stops.

import { useMemo, useState } from "react";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { DEFAULT_SORT, hasActiveFilters, type ListFilters, type SortKey } from "@/app/dashboard/announcements/_filters";

export function useAnnouncementListFilters() {
  const [category, setCategory] = useState("");
  const [searchText, setSearchText] = useState("");
  const [sort, setSort] = useState<SortKey>(DEFAULT_SORT);
  const [pinnedOnly, setPinnedOnly] = useState(false);
  const [page, setPage] = useState(1);
  const search = useDebouncedValue(searchText.trim(), 300);
  const filters: ListFilters = useMemo(() => ({ category, search, pinnedOnly, sort }), [category, search, pinnedOnly, sort]);

  return {
    filters, searchText, page, setPage,
    filtersActive: hasActiveFilters(filters) || searchText.trim() !== "",
    changeSearch:     (text: string)   => { setSearchText(text); setPage(1); },
    changeCategory:   (value: string)  => { setCategory(value);  setPage(1); },
    changeSort:       (value: SortKey) => { setSort(value);      setPage(1); },
    changePinnedOnly: (value: boolean) => { setPinnedOnly(value); setPage(1); },
    clear: () => { setCategory(""); setSearchText(""); setSort(DEFAULT_SORT); setPinnedOnly(false); setPage(1); },
  };
}
