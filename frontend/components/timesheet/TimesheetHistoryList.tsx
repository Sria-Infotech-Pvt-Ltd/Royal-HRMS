"use client";

// Every timesheet the person has had, newest first, with a filter so approved (or sent-back) weeks are one click away.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useFetch } from "@/hooks/useFetch";
import TimesheetStatusBadge from "@/components/timesheet/TimesheetStatusBadge";
import { API } from "@/lib/api/endpoints";
import { weekRangeLabel } from "@/lib/timesheet";
import type { PaginatedResponse } from "@/types/attendance";
import type { TimesheetRow, TimesheetStatus } from "@/types/timesheet";

type Filter = "all" | TimesheetStatus;
const FILTERS: Array<{ key: Filter; label: string }> = [
  { key: "all", label: "All" }, { key: "approved", label: "Approved" }, { key: "submitted", label: "With approver" },
  { key: "returned", label: "Sent back" }, { key: "draft", label: "Draft" },
];

function day(iso: string | null): string {
  return iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–";
}

export default function TimesheetHistoryList({ onOpen }: { onOpen: (weekStart: string) => void }) {
  const t = useT();
  const [filter, setFilter] = useState<Filter>("all");
  const { data, loading } = useFetch<PaginatedResponse<TimesheetRow>>(`${API.attendance.timesheets.myHistory}?page_size=100`, { refreshOnReturn: true });
  const rows = (data?.results ?? []).filter(row => filter === "all" || row.status === filter);
  return (
    <section className="ts-history">
      <nav className="ts-daychips" aria-label={t("Filter timesheets")}>
        {FILTERS.map(item => (
          <button key={item.key} type="button" className="ts-week" aria-current={filter === item.key ? "page" : undefined} onClick={() => setFilter(item.key)}>{t(item.label)}</button>
        ))}
      </nav>
      {loading && <p className="ts-muted">{t("Loading…")}</p>}
      {!loading && rows.length === 0 && <p className="ts-muted">{t("No timesheets here yet.")}</p>}
      {rows.map(row => (
        <button key={row.id} type="button" className="ts-hrow" onClick={() => onOpen(row.week_start)} aria-label={`${weekRangeLabel(row.week_start, row.week_end)}: ${t("Open")}`}>
          <strong>{weekRangeLabel(row.week_start, row.week_end)}</strong>
          <TimesheetStatusBadge status={row.status} isLate={row.is_late} />
          <span>{row.total_hours} h · {t("Billable")} {row.billable_hours} h</span>
          <span className="ts-muted">{row.status === "approved" ? `${t("Approved")} ${day(row.decided_at)}` : row.submitted_at ? `${t("Submitted")} ${day(row.submitted_at)}` : ""}{row.approver ? ` · ${row.approver}` : ""}</span>
          <i className="ti ti-chevron-right" aria-hidden="true" />
        </button>
      ))}
    </section>
  );
}
