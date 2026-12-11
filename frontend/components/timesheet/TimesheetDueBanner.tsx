"use client";

// A banner at the top of Home that stays until the timesheet is handed in. Weeks that still need the person: last week if it was
// never submitted (always "overdue"), and this week once it is not submitted or approved. A sheet sent back counts as not handed in.
// Nothing here blocks the person: it only keeps the missing sheet in front of them.

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import { useFetch } from "@/hooks/useFetch";
import { useWeeklyTimesheet } from "@/hooks/useWeeklyTimesheet";
import { API } from "@/lib/api/endpoints";
import { addDays, weekRangeLabel } from "@/lib/timesheet";
import { getViewAsEmployee } from "@/lib/viewAs";
import type { TimesheetStatus, TimesheetWeekView } from "@/types/timesheet";

const HANDED_IN: Array<TimesheetStatus | null> = ["submitted", "approved"];

interface Pending { week: string; end: string; isOverdue: boolean; isReturned: boolean }

/** Weeks the person still has to hand in, oldest first. `today` and the due date are ISO dates. */
export function pendingWeeks(current: { week_start: string; week_end: string; timesheet_status: TimesheetStatus | null; submitted: boolean } | null,
  previous: Pick<TimesheetWeekView, "week_start" | "week_end" | "status" | "is_late"> | null, today: string): Pending[] {
  const result: Pending[] = [];
  if (previous && !HANDED_IN.includes(previous.status)) {
    result.push({ week: previous.week_start, end: previous.week_end, isOverdue: true, isReturned: previous.status === "returned" });
  }
  if (current && !HANDED_IN.includes(current.timesheet_status) && !(current.timesheet_status === null && current.submitted)) {
    result.push({ week: current.week_start, end: current.week_end, isOverdue: today > addDays(current.week_start, 4), isReturned: current.timesheet_status === "returned" });
  }
  return result;
}

export default function TimesheetDueBanner() {
  const t = useT();
  const { data: current } = useWeeklyTimesheet();
  const previousWeek = current ? addDays(current.week_start, -7) : null;
  const { data: previous } = useFetch<TimesheetWeekView>(previousWeek ? API.attendance.timesheets.myWeekView(previousWeek) : null, { refreshOnReturn: true });
  if (getViewAsEmployee() || !current) return null;
  const today = new Date().toLocaleDateString("en-CA");
  const items = pendingWeeks(current, previous && previous.week_start === previousWeek ? previous : null, today);
  if (items.length === 0) return null;
  return (
    <div role="region" aria-label={t("Timesheets to submit")} style={{ display: "grid", gap: 8, margin: "0 0 14px" }}>
      {items.map(item => (
        <div key={item.week} data-overdue={item.isOverdue}
          style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", padding: "10px 14px", borderRadius: 12,
            border: `1px solid var(--${item.isOverdue || item.isReturned ? "crit" : "warn"})`, background: "var(--surface)" }}>
          <i className="ti ti-clock-exclamation" aria-hidden="true" />
          <div style={{ flex: "1 1 240px", fontSize: 13 }}>
            <b>{item.isReturned ? t("Timesheet sent back") : item.isOverdue ? t("Timesheet overdue") : t("Timesheet due this week")}</b>{" · "}
            {weekRangeLabel(item.week, item.end)}
            <div style={{ fontSize: 12, color: "var(--muted)" }}>
              {item.isReturned ? t("Your approver sent it back. Fix the hours and resubmit.") : t("Everyone fills a timesheet every week, even without projects: use the Internal row.")}
            </div>
          </div>
          <Link className="rvbtn pri" href={`/dashboard/ess?tab=timesheet&week=${item.week}`}>{item.isReturned ? t("Fix and resubmit") : t("Fill timesheet")}</Link>
        </div>
      ))}
    </div>
  );
}
