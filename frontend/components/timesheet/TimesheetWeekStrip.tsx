"use client";

// The last six weeks as chips with a coloured dot for each week's state, so a missing or sent-back week stands out at a glance.
// Grey = not started, amber = draft or with the approver, red = sent back, green = approved. Clicking a chip opens that week.

import { useT } from "@/hooks/useI18n";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { addDays, currentMonday, dayNumber, weekRangeLabel } from "@/lib/timesheet";
import type { PaginatedResponse } from "@/types/attendance";
import type { TimesheetRow, TimesheetStatus } from "@/types/timesheet";

const WEEKS_SHOWN = 6;
const DOT: Record<TimesheetStatus | "none", string> = { none: "var(--muted)", draft: "var(--warn)", submitted: "var(--warn)", returned: "var(--crit)", approved: "var(--ok)" };
const WORD: Record<TimesheetStatus | "none", string> = { none: "not started", draft: "draft", submitted: "submitted", returned: "sent back", approved: "approved" };

interface Props { current: string; onGoToWeek: (weekStart: string) => void }

export default function TimesheetWeekStrip({ current, onGoToWeek }: Props) {
  const t = useT();
  const { data } = useFetch<PaginatedResponse<TimesheetRow>>(`${API.attendance.timesheets.myHistory}?page_size=${WEEKS_SHOWN * 2}`, { refreshOnReturn: true });
  const byWeek = new Map((data?.results ?? []).map(row => [row.week_start, row.status]));
  const thisWeek = currentMonday();
  const weeks = Array.from({ length: WEEKS_SHOWN }, (_, index) => addDays(thisWeek, -7 * (WEEKS_SHOWN - 1 - index)));
  return (
    <nav aria-label={t("Recent weeks")} style={{ display: "flex", gap: 6, flexWrap: "wrap", margin: "8px 0" }}>
      {weeks.map(week => {
        const status = byWeek.get(week) ?? "none";
        return (
          <button key={week} type="button" className={`rvbtn${week === current ? " pri" : ""}`} aria-current={week === current ? "page" : undefined}
            aria-label={`${weekRangeLabel(week, addDays(week, 6))}: ${t(WORD[status])}`} onClick={() => onGoToWeek(week)} style={{ fontSize: 11.5 }}>
            <span aria-hidden="true" style={{ display: "inline-block", width: 8, height: 8, borderRadius: 999, background: DOT[status], marginRight: 6 }} />
            {dayNumber(week)}–{dayNumber(addDays(week, 6))} {new Date(`${week}T12:00:00`).toLocaleDateString("en-GB", { month: "short" })}
          </button>
        );
      })}
    </nav>
  );
}
