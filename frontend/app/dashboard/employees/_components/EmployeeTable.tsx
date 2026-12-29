"use client";

import type { UIEvent } from "react";
import type { DirectoryLayoutState } from "@/hooks/useDirectoryLayout";
import { useT } from "@/hooks/useI18n";
import { columnLabel, nextSort, tableStyle } from "@/lib/employeeDirectory";
import type { Employee } from "../_data";
import DirectoryColumnHeading from "./DirectoryColumnHeading";
import EmployeeTableRow from "./EmployeeTableRow";

interface Props {
  employees: Employee[];
  /** The columns to show, the fields they come from, and the sort. The employee's name is always the first column. */
  layout: DirectoryLayoutState;
  loading: boolean;
  fetchError: string;
  canEditOnboarding: boolean;
  canEdit: boolean;
  togglingId: string | null;
  onOpen: (id: string) => void;
  onToggleStatus: (employee: Employee) => void;
  onRetry: () => void;
  /** Refetches the directory after a "Perform an action" apply. */
  onActionApplied: () => void;
  /** Any filter or search narrows the list: the empty state then offers to clear them. */
  hasActiveFilters: boolean;
  onClearFilters: () => void;
}

/** Marks the table once it is scrolled sideways, so the fixed name column gets an edge (directory-theme.css). */
function markScrolled(event: UIEvent<HTMLDivElement>) {
  event.currentTarget.toggleAttribute("data-scrolled", event.currentTarget.scrollLeft > 0);
}

export default function EmployeeTable({
  employees, layout, loading, fetchError, canEditOnboarding, canEdit, togglingId, onOpen, onToggleStatus, onRetry, onActionApplied,
  hasActiveFilters, onClearFilters,
}: Props) {
  const t = useT();
  const { columns, fields, sort, setSort } = layout;
  const sortBy = (field: string) => setSort(nextSort(sort, field));
  return (
    <div className="tbl-wrap" onScroll={markScrolled}>
      {loading ? (
        <div className="flex items-center justify-center py-16 gap-2 text-[13px]" style={{ color: "var(--muted)" }}>
          <i className="ti ti-loader-2 animate-spin text-[20px]" style={{ color: "var(--brand)" }} />
          {t("Loading employees…")}
        </div>
      ) : fetchError ? (
        <div className="py-14 text-center">
          <i className="ti ti-alert-circle text-3xl block mb-2" style={{ color: "var(--crit)" }} />
          <p className="text-[13px]" style={{ color: "var(--muted)" }}>{fetchError}</p>
          <button onClick={onRetry} suppressHydrationWarning
            className="mt-3 text-[13px] font-medium px-4 py-2 rounded-lg border border-[var(--line)]" style={{ color: "var(--brand)" }}>
            {t("Retry")}
          </button>
        </div>
      ) : (
        // No overflow wrapper here: .tbl-wrap is the single scroll container, so the sticky header row
        // stays pinned while the rows scroll beneath it (a nested overflow-x-auto would capture it).
        <div>
          <div className="emp-table-min" style={tableStyle(columns, fields)}>
            <div className="tbl-h grid-cols-emp">
              <div className="emp-who"><DirectoryColumnHeading label={t("Employee")} sortField="full_name" sort={sort} onSort={sortBy} /></div>
              {columns.map(key => (
                <div key={key}>
                  <DirectoryColumnHeading label={t(columnLabel(key, fields))} sortField={fields.get(key)?.is_sortable ? key : null} sort={sort} onSort={sortBy} />
                </div>
              ))}
              <div className="emp-actions">{t("Action")}</div>
            </div>
            {employees.length === 0 ? (
              <div className="px-5 py-14 text-center" role="status">
                <i className="ti ti-users-group text-4xl block mb-3" style={{ color: "var(--faint)" }} />
                <p className="text-[13px]" style={{ color: "var(--muted)" }}>{t("No employees match your filters.")}</p>
                {hasActiveFilters && (
                  <button type="button" className="rvbtn" style={{ marginTop: 12 }} onClick={onClearFilters} suppressHydrationWarning>
                    {t("Clear filters")}
                  </button>
                )}
              </div>
            ) : (
              <div className="rows">
                {employees.map(e => (
                  <EmployeeTableRow
                    key={e.id}
                    employee={e}
                    columns={columns}
                    fields={fields}
                    canEditOnboarding={canEditOnboarding}
                    canEdit={canEdit}
                    toggling={togglingId === e.id}
                    onOpen={onOpen}
                    onToggleStatus={onToggleStatus}
                    onActionApplied={onActionApplied}
                  />
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
