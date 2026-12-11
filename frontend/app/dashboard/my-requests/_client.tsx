"use client";

import { useEffect, useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useUrlTab } from "@/hooks/useUrlTab";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import { LeaveRequest } from "../leave/_data";
import LeaveRequestDetailModal from "../leave/_components/LeaveRequestDetailModal";
import type { Expense } from "../expenses/_components/ExpenseClaims";
import ExpenseDetailModal from "../expenses/_components/ExpenseDetailModal";
import MyCorrectionDetailModal from "./_components/MyCorrectionDetailModal";
import HrHelpDetailModal from "./_components/HrHelpDetailModal";
import EmployeeRequestModal from "./_components/EmployeeRequestModal";
import type { WorkFromHomeRequest } from "@/types/workFromHome";
import type { HrHelpRequest } from "@/types/hrHelp";
import {
  DisplayStatus, MyCorrectionRequest, MyRequestItem, MyRequestKind, PaginatedResponse,
  REQUEST_TABS, STATUS_BADGE_CLASS, STATUS_FILTERS, STATUS_LABEL, TYPE_META,
  correctionToMyItem, expenseToMyItem, fmtSubmitted, hrHelpToMyItem, leaveToMyItem, toSortableTime, wfhToMyItem,
} from "./_data";
import DateInput from "@/components/shared/DateInput";
import { tr } from "@/lib/i18n/tr";

type SortKey = "submittedAt" | "lastUpdated" | "status";
const PAGE_SIZE = 10;

function RequestTypeBadge({ kind }: { kind: MyRequestKind }) {
  const meta = TYPE_META[kind];
  return (
    <span className="badge" style={{ background: meta.bg, color: meta.color, gap: 5 }}>
      <i className={`ti ${meta.icon}`} style={{ fontSize: 12 }} /> {tr(meta.label)}
    </span>
  );
}

function StatusChip({ status }: { status: DisplayStatus }) {
  return <span className={STATUS_BADGE_CLASS[status]}>{tr(STATUS_LABEL[status])}</span>;
}

// The selected tab lives in the address (?tab=leave) so a refresh stays on it; "all" is the default and keeps the address clean.
const REQUEST_TAB_KEYS: readonly ("all" | MyRequestKind)[] = ["all", "leave", "expense", "attendance_correction", "wfh", "hr_help"];

export default function MyRequestsClient() {
  const { showToast } = useToast();

  const [activeTab, setActiveTab] = useUrlTab<"all" | MyRequestKind>(REQUEST_TAB_KEYS, "all");
  const [search,       setSearch]       = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | DisplayStatus>("all");
  const [dateFrom,     setDateFrom]     = useState("");
  const [dateTo,       setDateTo]       = useState("");
  const [page,         setPage]         = useState(1);
  const [sortKey,      setSortKey]      = useState<SortKey>("submittedAt");
  const [sortDir,      setSortDir]      = useState<"asc" | "desc">("desc");

  const [detailItem, setDetailItem] = useState<MyRequestItem | null>(null);
  const [showNewRequest, setShowNewRequest] = useState(false);

  const { data: leaveRaw,      loading: leaveLoading,      error: leaveError,      refetch: refetchLeave } =
    useFetch<PaginatedResponse<LeaveRequest>>(`${API.leave.requests}?page_size=100`);
  const { data: expenseRaw,    loading: expenseLoading,    error: expenseError } =
    useFetch<PaginatedResponse<Expense>>(`${API.expenses.list}?page_size=100`);
  const { data: correctionRaw, loading: correctionLoading, error: correctionError } =
    useFetch<PaginatedResponse<MyCorrectionRequest>>(`${API.attendance.myCorrections}?page_size=100`);
  const { data: wfhRaw,        loading: wfhLoading,        error: wfhError } =
    useFetch<PaginatedResponse<WorkFromHomeRequest>>(`${API.workFromHome.requests}?page_size=100`);
  const { data: hrHelpRaw,     loading: hrHelpLoading,     error: hrHelpError,     refetch: refetchHrHelp } =
    useFetch<PaginatedResponse<HrHelpRequest>>(`${API.hrHelp.list}?page_size=100&mine=1`);

  const allItems: MyRequestItem[] = useMemo(() => [
    ...(leaveRaw?.results ?? []).map(leaveToMyItem),
    ...(expenseRaw?.results ?? []).map(expenseToMyItem),
    ...(correctionRaw?.results ?? []).map(correctionToMyItem),
    ...(wfhRaw?.results ?? []).map(wfhToMyItem),
    ...(hrHelpRaw?.results ?? []).map(hrHelpToMyItem),
  ], [leaveRaw, expenseRaw, correctionRaw, wfhRaw, hrHelpRaw]);

  const tabCounts = useMemo(() => ({
    all: allItems.length,
    leave: allItems.filter(i => i.kind === "leave").length,
    expense: allItems.filter(i => i.kind === "expense").length,
    attendance_correction: allItems.filter(i => i.kind === "attendance_correction").length,
    wfh: allItems.filter(i => i.kind === "wfh").length,
    hr_help: allItems.filter(i => i.kind === "hr_help").length,
  }), [allItems]);

  const filtered = useMemo(() => {
    return allItems.filter(item => {
      if (activeTab !== "all" && item.kind !== activeTab) return false;
      if (statusFilter !== "all" && item.displayStatus !== statusFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        if (!item.title.toLowerCase().includes(q) && !item.requestCode.toLowerCase().includes(q)) return false;
      }
      if (dateFrom && toSortableTime(item.submittedAt) < new Date(`${dateFrom}T00:00:00`).getTime()) return false;
      if (dateTo   && toSortableTime(item.submittedAt) > new Date(`${dateTo}T23:59:59`).getTime())   return false;
      return true;
    });
  }, [allItems, activeTab, statusFilter, search, dateFrom, dateTo]);

  const sorted = useMemo(() => {
    const arr = [...filtered];
    arr.sort((a, b) => {
      const cmp = sortKey === "status"
        ? a.displayStatus.localeCompare(b.displayStatus)
        : toSortableTime(a[sortKey]) - toSortableTime(b[sortKey]);
      return sortDir === "asc" ? cmp : -cmp;
    });
    return arr;
  }, [filtered, sortKey, sortDir]);

  useEffect(() => { setPage(1); }, [activeTab, statusFilter, search, dateFrom, dateTo]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / PAGE_SIZE));
  const pageItems  = sorted.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  function handleSort(key: SortKey) {
    if (key === sortKey) setSortDir(d => (d === "asc" ? "desc" : "asc"));
    else { setSortKey(key); setSortDir("desc"); }
  }

  function sortIcon(key: SortKey) {
    if (key !== sortKey) return "ti-arrows-sort";
    return sortDir === "asc" ? "ti-arrow-up" : "ti-arrow-down";
  }

  async function cancelLeave(id: string) {
    try {
      const res = await clientApi.patch<{ message: string }>(API.leave.requestDetail(id));
      showToast(res.data.message, "success");
      refetchLeave();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
      showToast(msg || tr("Failed to cancel leave request."), "error");
    } finally {
      setDetailItem(null);
    }
  }

  const loading = leaveLoading || expenseLoading || correctionLoading || wfhLoading || hrHelpLoading;
  const loadError = leaveError || expenseError || correctionError || wfhError || hrHelpError;

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">{tr("My Requests")}</div>
          <div className="page-sub">{tr("Track every leave, expense, and attendance correction request you’ve submitted")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-filled" onClick={() => setShowNewRequest(true)}>
            <i className="ti ti-plus" /> {tr("New request")}
          </button>
        </div>
      </div>

      <div className="tabs">
        {REQUEST_TABS.map(tab => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            suppressHydrationWarning
            className={`tab flex items-center gap-[7px] ${activeTab === tab.key ? "active" : ""}`}
          >
            <i className={`ti ${tab.icon} text-[15px]`} />
            {tr(tab.label)}
            <span className="badge badge-neutral" style={{ fontSize: 10 }}>{tabCounts[tab.key]}</span>
          </button>
        ))}
      </div>

      {loadError && (
        <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {loadError}</div>
      )}

      {/* Toolbar */}
      <div className="filter-bar">
        <div className="search-bar">
          <i className="ti ti-search" />
          <input
            type="text"
            placeholder={tr("Search by title or request ID…")}
            value={search}
            onChange={e => setSearch(e.target.value)}
            suppressHydrationWarning
          />
        </div>
        <select
          className="field-input field-select"
          style={{ width: 160 }}
          value={statusFilter}
          onChange={e => setStatusFilter(e.target.value as "all" | DisplayStatus)}
          suppressHydrationWarning
        >
          {STATUS_FILTERS.map(s => <option key={s.key} value={s.key}>{tr(s.label)}</option>)}
        </select>
        <DateInput className="field-input" style={{ width: 150 }} value={dateFrom} onChange={isoDate => setDateFrom(isoDate)} title={tr("Submitted from")} />
        <span style={{ fontSize: 12, color: "var(--on-variant)" }}>{tr("to")}</span>
        <DateInput className="field-input" style={{ width: 150 }} value={dateTo} onChange={isoDate => setDateTo(isoDate)} title={tr("Submitted to")} />
      </div>

      <div className="card">
        <div className="table-wrap">
          {loading && allItems.length === 0 ? (
            <div style={{ padding: "60px 20px", textAlign: "center" }}>
              <i className="ti ti-loader-2 spin" style={{ fontSize: 24, color: "var(--primary)" }} />
            </div>
          ) : sorted.length === 0 ? (
            <div className="empty-state">
              <i className="ti ti-inbox" />
              <h3>{tr("No requests found")}</h3>
              <p>{allItems.length === 0 ? tr("You haven't submitted any requests yet.") : tr("No requests match the selected filters.")}</p>
            </div>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>{tr("Request ID")}</th>
                  <th>{tr("Request Type")}</th>
                  <th>{tr("Title")}</th>
                  <th style={{ cursor: "pointer" }} onClick={() => handleSort("submittedAt")}>
                    {tr("Submitted Date")} <i className={`ti ${sortIcon("submittedAt")}`} />
                  </th>
                  <th style={{ cursor: "pointer" }} onClick={() => handleSort("status")}>
                    {tr("Status")} <i className={`ti ${sortIcon("status")}`} />
                  </th>
                  <th>{tr("Approver")}</th>
                  <th style={{ cursor: "pointer" }} onClick={() => handleSort("lastUpdated")}>
                    {tr("Last Updated")} <i className={`ti ${sortIcon("lastUpdated")}`} />
                  </th>
                  <th style={{ textAlign: "right" }}>{tr("Action")}</th>
                </tr>
              </thead>
              <tbody>
                {pageItems.map(item => (
                  <tr key={item.key} onClick={() => setDetailItem(item)} style={{ cursor: "pointer" }}>
                    <td className="font-mono text-xs">{item.requestCode}</td>
                    <td><RequestTypeBadge kind={item.kind} /></td>
                    <td>
                      <div style={{ fontWeight: 500 }}>{item.title}</div>
                      <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{item.detailSecondary}</div>
                    </td>
                    <td>{fmtSubmitted(item.submittedAt)}</td>
                    <td><StatusChip status={item.displayStatus} /></td>
                    <td style={{ color: "var(--on-variant)" }}>{item.approver}</td>
                    <td>{fmtSubmitted(item.lastUpdated)}</td>
                    <td style={{ textAlign: "right" }} onClick={e => e.stopPropagation()}>
                      <button className="btn btn-ghost btn-sm" onClick={() => setDetailItem(item)} suppressHydrationWarning>
                        <i className="ti ti-eye" /> {tr("View")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        {sorted.length > 0 && totalPages > 1 && (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 20px", borderTop: "1px solid var(--outline-v)" }}>
            <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
              {tr("Showing {from}–{to} of {total}", { from: (page - 1) * PAGE_SIZE + 1, to: Math.min(page * PAGE_SIZE, sorted.length), total: sorted.length })}
            </span>
            <div style={{ display: "flex", gap: 6 }}>
              <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}>
                <i className="ti ti-chevron-left" /> {tr("Prev")}
              </button>
              <button className="btn btn-ghost btn-sm" disabled={page >= totalPages} onClick={() => setPage(p => Math.min(totalPages, p + 1))}>
                {tr("Next")} <i className="ti ti-chevron-right" />
              </button>
            </div>
          </div>
        )}
      </div>

      {detailItem?.kind === "leave" && (
        <LeaveRequestDetailModal
          requestId={detailItem.id}
          initialData={detailItem.raw as LeaveRequest}
          onClose={() => setDetailItem(null)}
          onCancelRequest={detailItem.canCancel ? () => cancelLeave(detailItem.id) : undefined}
        />
      )}

      {detailItem?.kind === "expense" && (
        <ExpenseDetailModal
          initialData={detailItem.raw as Expense}
          onClose={() => setDetailItem(null)}
        />
      )}

      {detailItem?.kind === "attendance_correction" && (
        <MyCorrectionDetailModal
          request={detailItem.raw as MyCorrectionRequest}
          onClose={() => setDetailItem(null)}
        />
      )}

      {detailItem?.kind === "hr_help" && (
        <HrHelpDetailModal
          request={detailItem.raw as HrHelpRequest}
          onClose={() => setDetailItem(null)}
        />
      )}

      {showNewRequest && (
        <EmployeeRequestModal
          onClose={() => setShowNewRequest(false)}
          onSubmitted={() => {
            setShowNewRequest(false);
            showToast(tr("Your request was submitted."), "success");
            refetchHrHelp();
          }}
        />
      )}
    </div>
  );
}
