"use client";

// Position Change History of one employee (their full record and My Workspace): every request that was closed, newest first, with what it
// changed, who asked, who decided and why. Read-only: rows are added by the approval workflow and never edited or removed. An employee
// sees the approved changes of their own position; rejected and cancelled ones are shown to their manager and HR (decided by the server).

import { SectionCard } from "@/app/dashboard/employees/_components/EmployeeDrawerParts";
import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import { usePositionHistory } from "@/hooks/usePositionHistory";
import { formatDate } from "@/lib/formatDate";
import type { PositionHistoryRow } from "@/types/positionChange";
import PositionChangeStatusChip from "./PositionChangeStatusChip";
import "./positionChange.css";

export default function PositionHistorySection({ employeeCode }: { employeeCode: string }) {
  const t = useT();
  const { data, loading, error, setPage, refetch } = usePositionHistory(employeeCode);
  return (
    <SectionCard title={t("Position Change History")} list={false}>
      {loading && !data && <p className="hint">{t("Loading…")}</p>}
      {error && <p className="hint bad" role="alert">{t(error)} <button type="button" className="rvbtn" onClick={refetch}>{t("Retry")}</button></p>}
      {data && data.results.length === 0 && <p className="hint">{t("No position changes on record yet.")}</p>}
      {data && data.results.length > 0 && (
        <div className="pcr-history">{data.results.map(row => <HistoryEntry key={row.id} row={row} />)}</div>
      )}
      {data && data.total_pages > 1 && (
        <Pagination page={data.page} totalPages={data.total_pages} totalCount={data.count} pageSize={data.page_size} itemLabel="requests" onPageChange={setPage} />
      )}
    </SectionCard>
  );
}

function HistoryEntry({ row }: { row: PositionHistoryRow }) {
  const t = useT();
  const isApproved = row.final_status === "approved";
  const facts: [string, string][] = [
    [t("Previous position"), row.previous_position], [t("New position"), row.new_position], [t("Change type"), t(row.change_type_display)],
    [t("Previous department"), row.previous_department], [t("New department"), row.new_department], [t("Effective date"), formatDate(row.effective_date)],
    [t("Requested by"), row.requested_by_name], [isApproved ? t("Approved by") : t("Decided by"), row.decided_by_name], [t("Request number"), row.request_number],
    [t("Request date"), formatDate(row.requested_at)], [isApproved ? t("Approval date") : t("Decision date"), formatDate(row.decided_at)],
  ];
  return (
    <article>
      <header>
        <span>{row.previous_position || "—"} → {row.new_position}</span>
        <PositionChangeStatusChip status={row.final_status} isScheduled={row.is_scheduled} effectiveDate={row.effective_date} />
      </header>
      <dl className="pcr-facts">
        {facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || "—"}</dd></div>)}
        <div className="is-wide"><dt>{t("Reason")}</dt><dd className="pcr-text">{row.reason || "—"}</dd></div>
      </dl>
    </article>
  );
}
