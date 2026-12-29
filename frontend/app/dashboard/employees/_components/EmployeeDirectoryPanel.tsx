"use client";

// "All employees": the toolbar filters, the saved views, columns and added filters above the table, the table, and its pages.

import { useState } from "react";
import JoiningDateAlert from "@/components/employees/JoiningDateAlert";
import Pagination from "@/components/shared/Pagination";
import type { DirectoryLayoutState } from "@/hooks/useDirectoryLayout";
import type { DirectoryViewsState } from "@/hooks/useDirectoryViews";
import type { useEmployees } from "@/hooks/useEmployees";
import { useT } from "@/hooks/useI18n";
import type { EmployeeStatusFilter } from "../_data";
import ColumnChooserModal from "./ColumnChooserModal";
import DirectoryFilterChips from "./DirectoryFilterChips";
import DirectoryFilterModal from "./DirectoryFilterModal";
import EmployeeTable from "./EmployeeTable";
import EmployeeToolbar from "./EmployeeToolbar";
import SavedViewsMenu from "./SavedViewsMenu";

const STATUS_FILTERS: { value: "all" | EmployeeStatusFilter; label: string }[] = [
  { value: "all",            label: "All Statuses"   },
  { value: "active",         label: "Active"         },
  { value: "onboarding",     label: "Onboarding"     },
  { value: "onboarding_submitted", label: "Onboarding submitted or completed" },
  { value: "probation",      label: "Probation"      },
  { value: "notice_period",  label: "Notice Period"  },
  { value: "inactive",       label: "Exited"         },
  { value: "stage:pre_joining", label: "Pre-Joining" },
  { value: "stage:unknown",     label: "Joining date missing" },
  { value: "stage:terminated",  label: "Terminated" },
];

const PAGE_SIZE = 20;

/** The open dialog: the column chooser, or the filter at `index` (null: a new one). */
type OpenDialog = { kind: "columns" } | { kind: "filter"; index: number | null } | null;

interface Props {
  list: ReturnType<typeof useEmployees>;
  layout: DirectoryLayoutState;
  views: DirectoryViewsState;
  canImport: boolean;
  canEdit: boolean;
  canEditOnboarding: boolean;
  onBulkImport: () => void;
  onOpen: (id: string) => void;
}

export default function EmployeeDirectoryPanel({ list, layout, views, canImport, canEdit, canEditOnboarding, onBulkImport, onOpen }: Props) {
  const t = useT();
  const [dialog, setDialog] = useState<OpenDialog>(null);

  function clearAll() {
    layout.clearFilters();
    list.clearFilters();
  }

  return (
    <section className="panel">
      <div className="panel-h">
        <h2>
          {t("All")} <em className="hl">{t("employees")}</em>
          <span className="cnt">
            {list.search.trim()
              ? t("{count} matches for \"{query}\"", { count: list.totalCount, query: list.search.trim() })
              : t("{count} of {total}", { count: list.totalCount, total: list.total })}
          </span>
        </h2>
        <div className="dir-controls">
          <SavedViewsMenu state={views} />
          <button className="rvbtn" type="button" onClick={() => setDialog({ kind: "filter", index: null })} suppressHydrationWarning>
            <i className="ti ti-filter-plus" aria-hidden="true" /> {t("Add filter")}
          </button>
          <button className="rvbtn" type="button" onClick={() => setDialog({ kind: "columns" })} suppressHydrationWarning>
            <i className="ti ti-columns-3" aria-hidden="true" /> {t("Columns")}
          </button>
        </div>
      </div>
      <JoiningDateAlert missingCount={list.missingJoiningDates} onShow={() => list.setStatus("stage:unknown")} />
      <EmployeeToolbar
        search={list.search} onSearchChange={list.setSearch} onSearchSubmit={list.submitSearch} searching={list.loading}
        branch={list.branch} branchOptions={list.branchOptions} onBranchChange={list.setBranch}
        isAdmin={list.isAdmin} userBranch={list.userBranch}
        dept={list.dept} deptOptions={list.deptOptions} onDeptChange={list.setDept}
        employmentType={list.employmentType} onEmploymentTypeChange={list.setEmploymentType}
        accountAccess={list.accountAccess} onAccountAccessChange={list.setAccountAccess}
        status={list.status} statusFilters={STATUS_FILTERS} onStatusChange={list.setStatus}
        hasActiveFilters={list.hasActiveFilters} onClearFilters={clearAll}
        canImport={canImport} onBulkImport={onBulkImport}
      />
      <DirectoryFilterChips
        filters={layout.filters} fields={layout.fields} onEdit={index => setDialog({ kind: "filter", index })}
        onRemove={layout.removeFilter} onClearAll={clearAll}
      />
      {views.active?.has_removed_parts && (
        <p className="hint dir-note" role="status">
          <i className="ti ti-info-circle" aria-hidden="true" /> {t("Part of this view uses fields you can no longer see, so it was left out. The list may show more people than before.")}
        </p>
      )}

      <EmployeeTable
        employees={list.employees} layout={layout} loading={list.loading} fetchError={list.fetchError}
        canEditOnboarding={canEditOnboarding} canEdit={canEdit} togglingId={list.toggling}
        onOpen={onOpen} onToggleStatus={list.toggleStatus} onRetry={() => list.fetchEmployees()} onActionApplied={list.refetchAll}
        hasActiveFilters={list.hasActiveFilters || layout.filters.length > 0} onClearFilters={clearAll}
      />

      <Pagination
        page={list.page} totalPages={list.totalPages} totalCount={list.totalCount}
        pageSize={PAGE_SIZE} itemLabel={t("employees")} onPageChange={list.handlePageChange}
      />

      {dialog?.kind === "columns" && <ColumnChooserModal layout={layout} onClose={() => setDialog(null)} />}
      {dialog?.kind === "filter" && <DirectoryFilterModal layout={layout} index={dialog.index} onClose={() => setDialog(null)} />}
    </section>
  );
}
