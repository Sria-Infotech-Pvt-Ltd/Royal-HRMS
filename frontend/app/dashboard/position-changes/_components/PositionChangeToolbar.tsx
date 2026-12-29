"use client";

// Status buttons with their counts, then search (employee or request number), department and the request date range. All filters apply
// together. On a narrow panel, where the column headings are hidden, the order is chosen here instead.

import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeList } from "@/hooks/usePositionChangeList";
import { STATUS_FILTERS, STATUS_LABELS } from "@/lib/positionChange";
import type { PositionChangeScope, PositionChangeSortField, PositionChangeStatus } from "@/types/positionChange";

export const SORT_LABELS: Record<PositionChangeSortField, string> = {
  submitted_at: "Request date", effective_date: "Effective date", employee: "Employee", request_number: "Request number", change_type: "Change type", status: "Status",
};
// Keys of the table above, in its order.
const SORT_FIELDS = Object.keys(SORT_LABELS) as PositionChangeSortField[];

export default function PositionChangeToolbar({ scope, requests }: { scope: PositionChangeScope; requests: PositionChangeList }) {
  const t = useT();
  const { filters, setFilter, sort, sortBy, list } = requests;
  const counts = list.data?.status_counts;
  const total = STATUS_FILTERS[scope].reduce((sum, status) => sum + (counts?.[status] ?? 0), 0);
  const searchLabel = t("Search by employee name, ID or request number");
  // No number until the list has been read: "(0)" would say that there is nothing.
  const statusButton = (value: PositionChangeStatus | "", label: string, count: number) => (
    <button key={value || "all"} type="button" aria-pressed={filters.status === value} onClick={() => setFilter("status", value)}>{label}{counts && ` (${count})`}</button>
  );

  return (
    <>
      <div className="pcr-status" role="group" aria-label={t("Status")}>
        {statusButton("", t("All"), total)}
        {STATUS_FILTERS[scope].map(status => statusButton(status, t(STATUS_LABELS[status]), counts?.[status] ?? 0))}
      </div>
      <div className="toolbar" aria-busy={list.loading}>
        <div className="search">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" />
          </svg>
          <input type="search" placeholder={searchLabel} aria-label={searchLabel} value={filters.search} onChange={event => setFilter("search", event.target.value)} autoComplete="off" />
        </div>
        <select className="sel" value={filters.department} aria-label={t("Department")} onChange={event => setFilter("department", event.target.value)}>
          <option value="">{t("All departments")}</option>
          {list.data?.departments.map(name => <option key={name} value={name}>{name}</option>)}
        </select>
        <div className="pcr-dates">
          <span>{t("Request date")}</span>
          <DateInput className="finput" ariaLabel={t("Requested from")} value={filters.requested_from} max={filters.requested_to || undefined} onChange={iso => setFilter("requested_from", iso)} />
          <span>–</span>
          <DateInput className="finput" ariaLabel={t("Requested until")} value={filters.requested_to} min={filters.requested_from || undefined} onChange={iso => setFilter("requested_to", iso)} />
        </div>
        {/* The value is always one of SORT_FIELDS: the options below are built from it. */}
        <select className="sel pcr-sort-select" value={sort.field} aria-label={t("Sort by")} onChange={event => sortBy(event.target.value as PositionChangeSortField)}>
          {SORT_FIELDS.map(field => <option key={field} value={field}>{t("Sort: {column}", { column: t(SORT_LABELS[field]) })}</option>)}
        </select>
        {requests.hasActiveFilters && <button className="rvbtn ghost" type="button" onClick={requests.clearFilters}>{t("Clear filters")}</button>}
      </div>
    </>
  );
}
