"use client";

import Pagination from "@/components/shared/Pagination";
import { StatusBadge } from "@/components/performance/AppraisalFacts";
import { useT } from "@/hooks/useI18n";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import type { ApprovalTask, AppraisalRow, PaginatedResponse } from "@/types/performanceHub";

interface ApprovalsTabProps {
  data:      PaginatedResponse<AppraisalRow> | null
  isLoading: boolean
  error:     string
  onPage:    (page: number) => void
  onOpen:    (id: string) => void
}

const TASK_LABELS: Record<ApprovalTask, string> = {
  approve: "Approve appraisal",
  decide_increment: "Decide increment",
  decide_promotion: "Decide promotion",
  apply_increment: "Apply increment to salary",
};

/** The approver's inbox: appraisals waiting for a decision only they can take. Each opens the full appraisal. */
export default function ApprovalsTab({ data, isLoading, error, onPage, onOpen }: ApprovalsTabProps) {
  const t = useT();
  const rows = data?.results ?? [];
  return (
    <div className="card">
      {error && <div className="alert alert-error">{error}</div>}
      {isLoading && !data ? (
        <p className="perf-muted" role="status">{t("Loading…")}</p>
      ) : rows.length === 0 ? (
        <div className="empty-state cand-empty">
          <i className="ti ti-inbox" />
          <h3>{t("Nothing is waiting for your decision")}</h3>
          <p>{t("Appraisals appear here after HR calibration, when they need your approval or a compensation decision.")}</p>
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t("Employee")}</th><th>{t("Cycle")}</th><th>{t("Status")}</th><th>{t("Waiting for you")}</th><th>{t("Action")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id}>
                  <td>
                    <div className="cand-person">
                      <HolderAvatar name={row.employee_name} photoUrl={row.profile_photo_url} className="fid-avatar" />
                      <div className="cand-person-text"><strong>{row.employee_name}</strong><span>{[row.employee_code, row.employee_department].filter(Boolean).join(" · ")}</span></div>
                    </div>
                  </td>
                  <td>{row.cycle_name}</td>
                  <td><StatusBadge status={row.status} /></td>
                  <td><span className="perf-badges">{(row.waiting_for ?? []).map(task => <span key={task} className="badge badge-warn">{t(TASK_LABELS[task])}</span>)}</span></td>
                  <td><button type="button" className="btn btn-filled btn-sm" onClick={() => onOpen(row.id)}>{t("Open")}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pagination page={data.page} totalPages={data.total_pages} totalCount={data.count} pageSize={data.page_size} itemLabel="appraisals" onPageChange={onPage} />}
    </div>
  );
}
