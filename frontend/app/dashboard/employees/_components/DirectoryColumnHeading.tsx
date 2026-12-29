"use client";

// A heading of the directory table. When the server can sort by the column, a click sorts by it.

import { useT } from "@/hooks/useI18n";
import type { DirectorySort } from "@/types/employeeDirectory";

interface Props {
  label: string;
  /** The field to sort by; null for a column that cannot be sorted. */
  sortField: string | null;
  sort: DirectorySort | null;
  onSort: (field: string) => void;
}

export default function DirectoryColumnHeading({ label, sortField, sort, onSort }: Props) {
  const t = useT();
  if (sortField === null) return <>{label}</>;
  const direction = sort?.field === sortField ? sort.direction : null;
  return (
    <button type="button" className={`dir-sort${direction ? " is-on" : ""}`} title={t("Sort by {column}", { column: label })} onClick={() => onSort(sortField)}>
      {label}
      {direction
        ? <i className={`ti ${direction === "asc" ? "ti-arrow-up" : "ti-arrow-down"}`} role="img" aria-label={direction === "asc" ? t("Sorted ascending") : t("Sorted descending")} />
        : <i className="ti ti-arrows-sort" aria-hidden="true" />}
    </button>
  );
}
