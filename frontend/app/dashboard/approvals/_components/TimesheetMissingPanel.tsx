"use client";

// Approvals > Timesheets > "Not submitted": who in this manager's team or branch has not handed in the week's timesheet, whether
// they never started or only have a draft, and whether it is already overdue. The server limits the list to the person's scope.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useTimesheetMissing } from "@/hooks/useTimesheetMissing";
import { addDays, currentMonday, weekRangeLabel } from "@/lib/timesheet";
import { PersonAvatar, TabEmpty } from "./ApprovalTabChrome";

const STATE_LABEL = { not_started: "Not started", draft: "Draft only", returned: "Sent back" } as const;

export default function TimesheetMissingPanel() {
  const t = useT();
  const thisWeek = currentMonday();
  const [week, setWeek] = useState(addDays(thisWeek, -7));
  const [pageNumber, setPageNumber] = useState(1);
  const { page, loading, error } = useTimesheetMissing(week, pageNumber);
  const rows = page?.results ?? [];

  function chooseWeek(next: string) {
    setWeek(next);
    setPageNumber(1);
  }

  return (
    <div>
      <div role="group" aria-label={t("Choose week")} style={{ display: "flex", gap: 6, padding: "10px 16px", alignItems: "center", flexWrap: "wrap" }}>
        {[{ value: addDays(thisWeek, -7), label: "Last week" }, { value: thisWeek, label: "This week" }].map(option => (
          <button key={option.value} type="button" aria-pressed={week === option.value} onClick={() => chooseWeek(option.value)}
            className={`btn btn-sm ${week === option.value ? "btn-filled" : "btn-outline"}`}>{t(option.label)}</button>
        ))}
        <span style={{ fontSize: 12, color: "var(--muted)" }}>{weekRangeLabel(week, addDays(week, 6))}</span>
        {page && <span style={{ marginLeft: "auto", fontSize: 12 }}>{t("{count} not submitted", { count: page.count })}</span>}
      </div>
      <div className="table-wrap">
        <table aria-label={t("Timesheets not submitted")} className="tb-table">
          <thead><tr><th>{t("Employee")}</th><th>{t("Branch")}</th><th>{t("Where it stands")}</th><th>{t("Due")}</th></tr></thead>
          <tbody>
            {loading && <tr><td colSpan={4} style={{ textAlign: "center", padding: 24 }}>{t("Loading…")}</td></tr>}
            {!loading && error && <tr><td colSpan={4} role="alert" style={{ textAlign: "center", padding: 24 }}>{error}</td></tr>}
            {!loading && !error && rows.length === 0 && (
              <tr><td colSpan={4}><TabEmpty icon="ti-checks" title={t("Everyone has submitted.")} hint={t("Nobody in your scope is missing a timesheet for this week.")} /></td></tr>
            )}
            {!loading && rows.map(row => (
              <tr key={row.employee.id}>
                <td><div className="tb-person"><PersonAvatar name={row.employee.name} photoUrl={row.employee.profile_photo_url} /><div><div style={{ fontWeight: 600 }}>{row.employee.name}</div><div className="tb-sub">{row.employee.employee_id}</div></div></div></td>
                <td>{row.branch || "—"}</td>
                <td>{t(STATE_LABEL[row.state])}</td>
                <td style={{ color: row.is_overdue ? "var(--crit)" : undefined, fontWeight: row.is_overdue ? 700 : 400 }}>{row.is_overdue ? t("Overdue") : t("Due Friday")}</td>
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
    </div>
  );
}
