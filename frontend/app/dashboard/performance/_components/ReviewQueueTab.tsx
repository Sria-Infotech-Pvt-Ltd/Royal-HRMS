"use client";

import Pagination from "@/components/shared/Pagination";
import { StatusBadge } from "@/components/performance/AppraisalFacts";
import { useT } from "@/hooks/useI18n";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { STAGES, formatScore } from "@/lib/performanceHub";
import type { AppraisalRow, HubFilters, HrQueueData } from "@/types/performanceHub";

interface ReviewQueueTabProps {
  data:      HrQueueData | null
  filters:   HubFilters
  isLoading: boolean
  /** The label of the Overview card the list is narrowed to, if any. */
  cardLabel: string
  onFilter:  (patch: Partial<HubFilters>) => void
  onOpen:    (id: string) => void
}

function Scores({ row }: { row: AppraisalRow }) {
  const t = useT();
  const parts = [
    [t("Self"), formatScore(row.self_score) || row.self_rating],
    [t("Manager"), formatScore(row.manager_score) || row.manager_rating],
    [t("Final"), formatScore(row.final_score) || row.final_rating],
  ].filter(([, value]) => value);
  if (parts.length === 0) return <span className="perf-muted">—</span>;
  return <span className="perf-scores">{parts.map(([label, value]) => <span key={label}>{label} <strong>{value}</strong></span>)}</span>;
}

/** Every appraisal for the chosen filters, one server page at a time: open one to review, calibrate, approve or publish it. */
export default function ReviewQueueTab({ data, filters, isLoading, cardLabel, onFilter, onOpen }: ReviewQueueTabProps) {
  const t = useT();
  const page = data?.reviews;
  const rows = page?.results ?? [];
  return (
    <div className="perf-stack">
      <div className="cand-chips" aria-label={t("Active filters")}>
        <label className="cand-select">
          <span className="sr-only">{t("Status")}</span>
          <select className="field-input field-select" value={filters.status} onChange={event => onFilter({ status: STAGES.find(stage => stage.key === event.target.value)?.key ?? "", card: "" })}>
            <option value="">{t("All statuses")}</option>
            {STAGES.map(stage => <option key={stage.key} value={stage.key}>{t("{step} ({count})", { step: t(stage.short), count: data?.stats.by_status[stage.key] ?? 0 })}</option>)}
          </select>
        </label>
        {filters.card && (
          <span className="cand-chip">{cardLabel}<button type="button" aria-label={t("Remove card filter")} onClick={() => onFilter({ card: "" })}><i className="ti ti-x" aria-hidden="true" /></button></span>
        )}
        <span className="cand-chips-label" role="status">{t("{count} appraisals", { count: page?.count ?? 0 })}</span>
      </div>

      <div className="card">
        {isLoading && !data ? (
          <div className="cand-skeleton" role="status" aria-label={t("Loading reviews")}>{[0, 1, 2, 3].map(row => <div key={row} className="cand-skeleton-row"><span className="cand-skeleton-dot" /><span className="cand-skeleton-bar" /></div>)}</div>
        ) : rows.length === 0 ? (
          <div className="empty-state cand-empty">
            <i className="ti ti-list-details" />
            <h3>{t("No appraisals match these filters")}</h3>
            <p>{t("Try a different filter, or launch a cycle from the Cycles tab.")}</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t("Employee")}</th><th>{t("Cycle")}</th><th>{t("Reviewer")}</th><th>{t("Status")}</th><th>{t("Scores")}</th><th>{t("Action")}</th></tr></thead>
              <tbody>
                {rows.map(row => (
                  <tr key={row.id}>
                    <td>
                      <div className="cand-person">
                        <HolderAvatar name={row.employee_name} photoUrl={row.profile_photo_url} className="fid-avatar" />
                        <div className="cand-person-text"><strong>{row.employee_name}</strong><span>{[row.employee_code, row.employee_department, row.employee_designation].filter(Boolean).join(" · ")}</span></div>
                      </div>
                    </td>
                    <td>{row.cycle_name}</td>
                    <td>{row.manager_name || <span className="badge badge-error">{t("Not assigned")}</span>}</td>
                    <td>
                      <StatusBadge status={row.status} isOverdue={row.is_overdue} />
                      {row.has_disagreement && <span className="badge badge-warn">{t("Disagreement")}</span>}
                      {row.pending_decisions.length > 0 && <span className="badge badge-info">{t("Decision pending")}</span>}
                    </td>
                    <td><Scores row={row} /></td>
                    <td><button type="button" className="btn btn-filled btn-sm" onClick={() => onOpen(row.id)}>{t("Open")}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {page && (
          <Pagination page={page.page} totalPages={page.total_pages} totalCount={page.count} pageSize={page.page_size} itemLabel="appraisals" onPageChange={next => onFilter({ page: next })} />
        )}
      </div>
    </div>
  );
}
