"use client";

// What the Employee Directory table shows: the chosen columns, the added filters and the sort, with the fields to choose from.

import { useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { fieldsByKey, STANDARD_COLUMNS } from "@/lib/employeeDirectory";
import type { DirectoryCatalogue, DirectoryConfig, DirectoryFilter, DirectorySort } from "@/types/employeeDirectory";

const NAME_COLUMN_FIELDS = ["full_name", "employee_id"];   // always on screen, so sorting by them outlives any column

export function useDirectoryLayout() {
  const { data: catalogue, loading, error, refetch } = useFetch<DirectoryCatalogue>(API.employees.directory.fields);
  const [columns, setColumnList] = useState<string[]>(STANDARD_COLUMNS);
  const [filters, setFilters] = useState<DirectoryFilter[]>([]);
  const [sort, setSort] = useState<DirectorySort | null>(null);
  const [isReady, setIsReady] = useState(false);
  const fields = useMemo(() => fieldsByKey(catalogue), [catalogue]);

  /** Hiding the column the table is sorted by also ends that sort: an order with no visible reason only confuses. */
  function setColumns(next: string[]) {
    setColumnList(next);
    setSort(current => (current && ![...next, ...NAME_COLUMN_FIELDS].includes(current.field) ? null : current));
  }

  /** `index` null adds the filter; otherwise it replaces the one at that place. */
  function saveFilter(filter: DirectoryFilter, index: number | null) {
    setFilters(current => (index === null ? [...current, filter] : current.map((item, place) => (place === index ? filter : item))));
  }

  function apply(config: Omit<DirectoryConfig, "toolbar">) {
    setColumnList(config.columns);
    setFilters(config.filters);
    setSort(config.sort);
  }

  return {
    catalogue, fields, isCatalogueLoading: loading, catalogueError: error, refetchCatalogue: refetch,
    columns, setColumns, filters, saveFilter, sort, setSort,
    removeFilter: (index: number) => setFilters(current => current.filter((_, place) => place !== index)),
    clearFilters: () => setFilters([]),
    apply, isReady, markReady: () => setIsReady(true),
  };
}

export type DirectoryLayoutState = ReturnType<typeof useDirectoryLayout>;
