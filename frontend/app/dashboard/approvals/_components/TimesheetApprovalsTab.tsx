"use client";

// Approvals > Timesheets: the weekly timesheets waiting for this person (or, with the filter, every one they can see), with
// employee, week, project / billable / attendance hours and when it was submitted. "Review" opens the read-only sheet.

import { useState } from "react";
import TimesheetStatusBadge from "@/components/timesheet/TimesheetStatusBadge";
import { useT } from "@/hooks/useI18n";
import { useTimesheetQueue, type QueueFilter } from "@/hooks/useTimesheetQueue";
import { weekRangeLabel } from "@/lib/timesheet";
import TimesheetDetailDrawer from "./TimesheetDetailDrawer";
import TimesheetMissingPanel from "./TimesheetMissingPanel";
import { PersonAvatar, TabEmpty, TabHeader } from "./ApprovalTabChrome";
import { ApprovalTabStyles } from "./approvalTabStyles";
import { formatDate } from "@/lib/formatDate";

const FILTERS: { value: QueueFilter | "missing"; label: string }[] = [
  { value: "submitted", label: "Waiting for me" },
  { value: "approved", label: "Approved" },
  { value: "returned", label: "Sent back" },
  { value: "all", label: "All" },
  { value: "missing", label: "Not submitted" },
];

/** Billable hours as a whole percentage of the week's project hours (0 when there are none). */
function billableShare(billable: number | string, total: number | string): number {
  const totalHours = Number(total);
  return totalHours > 0 ? Math.min(100, Math.round((Number(billable) / totalHours) * 100)) : 0;
}

function submittedOn(iso: string | null): string {
  return iso ? formatDate(iso) : "—";
}

export default function TimesheetApprovalsTab() {
  const t = useT();
  const [filter, setFilter] = useState<QueueFilter | "missing">("submitted");
  const [pageNumber, setPageNumber] = useState(1);
  const [openId, setOpenId] = useState<string | null>(null);
  const { page, loading, error, refetch } = useTimesheetQueue(filter === "missing" ? "submitted" : filter, pageNumber);
  const rows = page?.results ?? [];
  const lateCount = rows.filter(row => row.is_late).length;

  function chooseFilter(next: QueueFilter | "missing") {
    setFilter(next);
    setPageNumber(1);
  }

  return (
    <div className="card" style={{ overflow: "hidden" }}>
      <ApprovalTabStyles />
      <TabHeader
        icon="ti-clock-check" accent="#9333ea" title={t("Timesheets")} subtitle={t("Weekly timesheets from your team, ready to review.")}
        stats={[
          { label: "Waiting for you", value: page?.pending_count ?? 0, icon: "ti-hourglass", accent: "#d97706", isUrgent: (page?.pending_count ?? 0) > 0 },
          { label: "Shown", value: rows.length, icon: "ti-list", accent: "#2563eb" },
          { label: "Sent in late", value: lateCount, icon: "ti-alarm", accent: "#dc2626" },
        ]}
        actions={(
          <div role="group" aria-label={t("Filter timesheets")} style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {FILTERS.map(option => (
              <button key={option.value} type="button" aria-pressed={filter === option.value} onClick={() => chooseFilter(option.value)}
                className={`btn btn-sm ${filter === option.value ? "btn-filled" : "btn-outline"}`}>
                {option.value === "submitted" && page ? t("{label} ({count})", { label: t(option.label), count: page.pending_count }) : t(option.label)}
              </button>
            ))}
          </div>
        )}
      />
      {filter === "missing" ? <TimesheetMissingPanel /> : (<>
      <div className="table-wrap">
        <table aria-label={t("Timesheets")} className="tb-table">
          <thead>
            <tr><th>{t("Employee")}</th><th>{t("Week")}</th><th>{t("Project hours")}</th><th>{t("Billable")}</th><th>{t("Attendance")}</th><th>{t("Submitted")}</th><th>{t("Status")}</th><th /></tr>
          </thead>
          <tbody>
            {loading && <tr><td colSpan={8} style={{ textAlign: "center", padding: 24 }}>{t("Loading…")}</td></tr>}
            {!loading && error && <tr><td colSpan={8} role="alert" style={{ textAlign: "center", padding: 24 }}>{error}</td></tr>}
            {!loading && !error && rows.length === 0 && (
              <tr><td colSpan={8}>
                <TabEmpty
                  icon="ti-checks"
                  title={filter === "submitted" ? t("No timesheets are waiting for you.") : t("No timesheets to show.")}
                  hint={filter === "submitted" ? t("When your team submits a week, it appears here for review.") : t("Try another filter above.")}
                />
              </td></tr>
            )}
            {!loading && rows.map(row => (
              <tr key={row.id}>
                <td>
                  <div className="tb-person">
                    <PersonAvatar name={row.employee.name} photoUrl={row.employee.profile_photo_url} />
                    <div><div style={{ fontWeight: 600 }}>{row.employee.name}</div><div className="tb-sub">{row.employee.employee_id}</div></div>
                  </div>
                </td>
                <td>{weekRangeLabel(row.week_start, row.week_end)}</td>
                <td className="tb-hours"><b>{row.total_hours}</b></td>
                <td className="tb-hours">
                  <b>{row.billable_hours}</b>
                  <div className="tb-meter" aria-hidden="true"><i style={{ width: `${billableShare(row.billable_hours, row.total_hours)}%` }} /></div>
                </td>
                <td>{row.attendance_hours}</td>
                <td>{submittedOn(row.submitted_at)}</td>
                <td><TimesheetStatusBadge status={row.status} isLate={row.is_late} /></td>
                <td><button className="btn btn-outline btn-sm" onClick={() => setOpenId(row.id)}>{t("Review")}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {page && page.total_pages > 1 && (
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", alignItems: "center", padding: "10px 16px" }}>
          <button className="btn btn-outline btn-sm" disabled={pageNumber <= 1} onClick={() => setPageNumber(pageNumber - 1)}>{t("Previous")}</button>
          <span style={{ fontSize: 12 }}>{t("Page {page} of {total}", { page: page.page, total: page.total_pages })}</span>
          <button className="btn btn-outline btn-sm" disabled={pageNumber >= page.total_pages} onClick={() => setPageNumber(pageNumber + 1)}>{t("Next")}</button>
        </div>
      )}
      </>)}
      <TimesheetDetailDrawer timesheetId={openId} onClose={() => setOpenId(null)} onChanged={refetch} />
    </div>
  );
}
