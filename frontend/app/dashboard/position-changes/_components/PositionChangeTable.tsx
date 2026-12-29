"use client";

import LoadingState from "@/components/LoadingState";
import PositionChangeStatusChip from "@/components/positionChange/PositionChangeStatusChip";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeList } from "@/hooks/usePositionChangeList";
import { formatDate } from "@/lib/formatDate";
import type { PositionChangeSort } from "@/lib/positionChange";
import type { PositionChangeRow, PositionChangeScope, PositionChangeSortField } from "@/types/positionChange";

const COLUMNS: { label: string; sortField?: PositionChangeSortField }[] = [
  { label: "Request number", sortField: "request_number" }, { label: "Employee", sortField: "employee" }, { label: "Current position" },
  { label: "New position" }, { label: "Change type", sortField: "change_type" }, { label: "Requested by" }, { label: "Request date", sortField: "submitted_at" },
  { label: "Effective date", sortField: "effective_date" }, { label: "Status", sortField: "status" }, { label: "Actions" },
];

interface Props {
  scope: PositionChangeScope;
  requests: PositionChangeList;
  onOpen: (requestId: string) => void;
}

export default function PositionChangeTable({ scope, requests, onOpen }: Props) {
  const t = useT();
  const { data, loading, error, refetch } = requests.list;
  if (loading && !data) return <div className="tbl-wrap"><LoadingState /></div>;
  if (error) {
    return (
      <div className="tbl-wrap pcr-note">
        <p role="alert" style={{ color: "var(--crit)" }}>{t(error)}</p>
        <button type="button" className="rvbtn" onClick={refetch}>{t("Retry")}</button>
      </div>
    );
  }
  if (!data || data.results.length === 0) {
    const nothingYet = scope === "mine" ? t("You have not requested a position change yet.") : t("No position change requests yet.");
    return <div className="tbl-wrap pcr-note"><p role="status">{requests.hasActiveFilters ? t("No requests match your filters.") : nothingYet}</p></div>;
  }
  return (
    <div className="tbl-wrap" role="table" aria-label={t("Position Change Approvals")}>
      <div className="tbl-h grid-cols-pcr" role="row">
        {COLUMNS.map(({ label, sortField }) => <HeaderCell key={label} label={label} sortField={sortField} sort={requests.sort} onSort={requests.sortBy} />)}
      </div>
      <div className="rows" role="rowgroup">
        {data.results.map(row => <RequestRow key={row.id} row={row} onOpen={onOpen} />)}
      </div>
    </div>
  );
}

function HeaderCell({ label, sortField, sort, onSort }: { label: string; sortField?: PositionChangeSortField; sort: PositionChangeSort; onSort: (field: PositionChangeSortField) => void }) {
  const t = useT();
  if (!sortField) return <div role="columnheader">{t(label)}</div>;
  const isSorted = sort.field === sortField;
  const arrow = !isSorted ? "ti-arrows-sort" : sort.isDescending ? "ti-sort-descending" : "ti-sort-ascending";
  return (
    <div role="columnheader" aria-sort={!isSorted ? "none" : sort.isDescending ? "descending" : "ascending"}>
      <button type="button" className={`pcr-sort${isSorted ? " on" : ""}`} onClick={() => onSort(sortField)}>{t(label)} <i className={`ti ${arrow}`} aria-hidden /></button>
    </div>
  );
}

function RequestRow({ row, onOpen }: { row: PositionChangeRow; onOpen: (requestId: string) => void }) {
  const t = useT();
  return (
    <div className="tr grid-cols-pcr" role="row">
      <div role="cell" data-label={t("Request number")} className="pcr-main">{row.request_number ?? "—"}</div>
      <div role="cell" data-label={t("Employee")}><div className="pcr-main">{row.employee.name}</div><div className="pcr-sub">{row.employee.employee_id}</div></div>
      <div role="cell" data-label={t("Current position")}>{row.current_position || "—"}<div className="pcr-sub">{row.current_department}</div></div>
      <div role="cell" data-label={t("New position")}>{row.new_position || "—"}<div className="pcr-sub">{row.new_department}</div></div>
      <div role="cell" data-label={t("Change type")}>{row.change_type_display ? t(row.change_type_display) : "—"}</div>
      <div role="cell" data-label={t("Requested by")}>{row.requested_by?.name ?? "—"}</div>
      <div role="cell" data-label={t("Request date")}>{formatDate(row.submitted_at) || "—"}</div>
      <div role="cell" data-label={t("Effective date")}>{formatDate(row.effective_date) || "—"}</div>
      <div role="cell" data-label={t("Status")}><PositionChangeStatusChip status={row.status} isScheduled={row.is_scheduled} effectiveDate={row.effective_date} /></div>
      <div role="cell" className="pcr-actions">
        <button className="rvbtn" type="button" onClick={() => onOpen(row.id)} aria-label={t("View request of {name}", { name: row.employee.name })}>{t("View")}</button>
      </div>
    </div>
  );
}
