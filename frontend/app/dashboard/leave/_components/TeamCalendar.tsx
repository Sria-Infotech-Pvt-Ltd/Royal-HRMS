"use client";

import { useState } from "react";
import { useCalendarExtras } from "@/hooks/useCalendarExtras";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { LeaveTypeKey } from "../_data";
import { tr } from "@/lib/i18n/tr";
import TeamCalendarGrid from "./TeamCalendarGrid";
import TeamCalendarMonthList from "./TeamCalendarMonthList";
import TeamCalendarSide from "./TeamCalendarSide";
import { TeamCalendarStyles } from "./teamCalendarStyles";
import {
  MONTH_NAMES, busiestDay, countsByDay, dayEvents, defaultDay, isoDay, visibleEvents, type CalEvent,
} from "./teamCalendarModel";

/** Who is away, month by month: a month grid tinted by how many people are out, and a panel for the day you pick. */
export default function TeamCalendar() {
  const now = new Date();
  const [year,  setYear]  = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth());
  const [picked, setPicked] = useState<string | null>(null);
  const [hiddenTypes, setHiddenTypes] = useState<ReadonlySet<LeaveTypeKey>>(new Set());

  const { data, loading } = useFetch<CalEvent[]>(API.leave.calendar + `?year=${year}&month=${month + 1}`);

  const extras = useCalendarExtras(year, month);

  const allEvents = data ?? [];
  const events    = visibleEvents(allEvents, hiddenTypes);
  const counts    = countsByDay(events, year, month);
  const todayIso  = isoDay(now.getFullYear(), now.getMonth(), now.getDate());
  // Nothing picked yet (or the month just changed): show today, else the first day someone is away.
  const selectedIso = picked ?? defaultDay(counts, year, month, todayIso);
  const peopleAway = new Set(events.map(event => event.employee_code || event.employee_name)).size;
  const leaveDays  = events.reduce((sum, event) => sum + Number(event.total_days), 0);

  function goTo(nextYear: number, nextMonth: number) {
    setYear(nextYear);
    setMonth(nextMonth);
    setPicked(null);
  }
  function toggleType(type: LeaveTypeKey) {
    setHiddenTypes(current => {
      const next = new Set(current);
      if (next.has(type)) next.delete(type); else next.add(type);
      return next;
    });
  }

  return (
    <div className="tc">
      <TeamCalendarStyles />
      <section className="tc-main">
        <div className="tc-head">
          <div className="tc-title">{tr(MONTH_NAMES[month])}<em>{year}</em></div>
          <div className="tc-nav">
            <button type="button" className="tc-btn" aria-label={tr("Previous month")}
              onClick={() => (month === 0 ? goTo(year - 1, 11) : goTo(year, month - 1))}><i className="ti ti-chevron-left" /></button>
            <button type="button" className="tc-btn is-brand" onClick={() => goTo(now.getFullYear(), now.getMonth())}>{tr("Today")}</button>
            <button type="button" className="tc-btn" aria-label={tr("Next month")}
              onClick={() => (month === 11 ? goTo(year + 1, 0) : goTo(year, month + 1))}><i className="ti ti-chevron-right" /></button>
          </div>
        </div>
        <TeamCalendarGrid year={year} month={month} events={events} counts={counts} todayIso={todayIso}
          selectedIso={selectedIso} loading={loading} onSelect={setPicked} extras={extras} />
      </section>
      <TeamCalendarSide year={year} month={month} allEvents={allEvents} peopleAway={peopleAway}
        leaveDays={leaveDays} busiest={busiestDay(counts)} selectedIso={selectedIso} dayEvents={dayEvents(events, selectedIso)}
        hiddenTypes={hiddenTypes} onToggleType={toggleType} onSelect={setPicked} extras={extras} todayIso={todayIso} />
      <TeamCalendarMonthList events={events} monthStartIso={isoDay(year, month, 1)} onSelect={setPicked} />
    </div>
  );
}
