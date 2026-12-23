"use client";

import type { CSSProperties } from "react";
import { LEAVE_TYPE_CONFIG, type LeaveTypeKey } from "../_data";
import TeamCalendarDayExtras from "./TeamCalendarDayExtras";
import type { CalendarBirthday, CalendarHoliday } from "@/hooks/useCalendarExtras";
import TeamCalendarPerson, { accentOf } from "./TeamCalendarPerson";
import { tr } from "@/lib/i18n/tr";
import { MONTH_NAMES, shortDate, weekdayName, type CalEvent } from "./teamCalendarModel";

interface Props {
  year:         number;
  month:        number;
  /** Every leave this month, before the type filter (so a hidden type can be switched back on). */
  allEvents:    CalEvent[];
  peopleAway:   number;
  leaveDays:    number;
  busiest:      { day: number; count: number } | null;
  selectedIso:  string;
  dayEvents:    CalEvent[];
  hiddenTypes:  ReadonlySet<LeaveTypeKey>;
  onToggleType: (type: LeaveTypeKey) => void;
  onSelect:     (iso: string) => void;
  extras:       { holidays: CalendarHoliday[]; birthdays: CalendarBirthday[] };
  todayIso:     string;
}

export default function TeamCalendarSide(props: Props) {
  const { year, month, allEvents, peopleAway, leaveDays, busiest, selectedIso, dayEvents, hiddenTypes, onToggleType, onSelect, extras, todayIso } = props;
  const usedTypes = [...new Set(allEvents.map(event => event.leave_type))];
  const busiestIso = busiest ? `${selectedIso.slice(0, 8)}${String(busiest.day).padStart(2, "0")}` : null;
  const dayNumber = Number(selectedIso.slice(8, 10));

  return (
    <aside className="tc-side">
      <div className="tc-kpis">
        <div className="tc-kpi"><small>{tr("People away")}</small><b>{peopleAway}</b></div>
        <div className="tc-kpi" style={{ "--tc-accent": "var(--info, #0ea5e9)" } as CSSProperties}><small>{tr("Leave days")}</small><b>{leaveDays}</b></div>
        {busiest && busiestIso && (
          <button type="button" className="tc-kpi is-wide" style={{ "--tc-accent": "var(--warn, #f59e0b)" } as CSSProperties} onClick={() => onSelect(busiestIso)}>
            <span>
              <small>{tr("Busiest day")}</small>
              <b>{weekdayName(busiestIso)}, {busiest.day} {tr(MONTH_NAMES[month])} · {tr("{count} on leave", { count: busiest.count })}</b>
            </span>
            <i className="ti ti-flame" />
          </button>
        )}
      </div>

      {usedTypes.length > 0 && (
        <div>
          <div className="tc-sec" style={{ marginBottom: 8 }}>{tr("Leave types")}</div>
          <div className="tc-types">
            {usedTypes.map(type => (
              <button key={type} type="button" className={`tc-type${hiddenTypes.has(type) ? " is-off" : ""}`} style={accentOf(type)}
                aria-pressed={!hiddenTypes.has(type)} onClick={() => onToggleType(type)}>
                <i />{LEAVE_TYPE_CONFIG[type]?.label ?? type}
              </button>
            ))}
          </div>
        </div>
      )}

      <div>
        <div className="tc-dayhead" style={{ marginBottom: 12 }}>
          <div className="tc-datebox"><small>{tr(weekdayName(selectedIso)).toUpperCase()}</small><b>{dayNumber}</b></div>
          <div>
            <h4>{tr("Away on {date}", { date: shortDate(selectedIso) })}</h4>
            <p>{tr("{count} on leave", { count: dayEvents.length })}</p>
          </div>
        </div>
        {dayEvents.length > 0 ? (
          <div className="tc-people">{dayEvents.map(event => <TeamCalendarPerson key={event.id} event={event} />)}</div>
        ) : (
          <div className="tc-empty"><i className="ti ti-mood-smile" />{tr("Nobody is away on {date}.", { date: shortDate(selectedIso) })}</div>
        )}
        <TeamCalendarDayExtras selectedIso={selectedIso} todayIso={todayIso} holidays={extras.holidays} birthdays={extras.birthdays} />
      </div>

      {allEvents.length === 0 && (
        <div className="tc-empty"><i className="ti ti-calendar-off" />{tr("No approved leaves for {month} {year}.", { month: tr(MONTH_NAMES[month]), year })}</div>
      )}
    </aside>
  );
}
