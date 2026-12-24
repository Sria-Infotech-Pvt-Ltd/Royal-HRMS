"use client";

import type { CSSProperties } from "react";
import { LEAVE_TYPE_CONFIG } from "../_data";
import { tr } from "@/lib/i18n/tr";
import type { CalendarBirthday, CalendarHoliday } from "@/hooks/useCalendarExtras";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import {
  DAY_NAMES, MONTH_NAMES, buildCells, dayEvents, heatLevel, isoDay, type CalEvent,
} from "./teamCalendarModel";

const FACES_PER_DAY = 2;

interface Props {
  year:        number;
  month:       number;
  events:      CalEvent[];
  counts:      number[];
  todayIso:    string;
  selectedIso: string;
  loading:     boolean;
  onSelect:    (iso: string) => void;
  extras:      { holidays: CalendarHoliday[]; birthdays: CalendarBirthday[] };
}

function accent(event: CalEvent): CSSProperties {
  return { "--tc-accent": LEAVE_TYPE_CONFIG[event.leave_type]?.color ?? "var(--primary)" } as CSSProperties;
}

export default function TeamCalendarGrid({ year, month, events, counts, todayIso, selectedIso, loading, onSelect, extras }: Props) {
  const cells = buildCells(year, month);
  const maxCount = Math.max(0, ...counts);

  return (
    <>
      <div className="tc-dow" aria-hidden="true">
        {DAY_NAMES.map(name => <span key={name}>{tr(name).toUpperCase()}</span>)}
      </div>

      {loading ? (
        <div className="tc-grid" role="status" aria-label={tr("Loading…")}>
          {cells.map((day, index) => <div key={index} className="tc-skel" style={day ? undefined : { visibility: "hidden" }} />)}
        </div>
      ) : (
        <div className="tc-grid is-swap" key={`${year}-${month}`}>
          {cells.map((day, index) => {
            if (!day) return <div key={index} className="tc-day is-blank" aria-hidden="true" />;
            const iso = isoDay(year, month, day);
            const away = dayEvents(events, iso);
            const people = counts[day - 1];
            const hasHoliday = extras.holidays.some(holiday => holiday.date === iso);
            const hasBirthday = extras.birthdays.some(person => person.date === iso);
            const classes = [
              "tc-day",
              `heat-${heatLevel(people, maxCount)}`,
              index % 7 === 0 || index % 7 === 6 ? "is-weekend" : "",
              iso === todayIso ? "is-today" : "",
              iso < todayIso ? "is-past" : "",
              iso === selectedIso ? "is-selected" : "",
            ].filter(Boolean).join(" ");
            const label = people > 0
              ? tr("{day} {month}, {count} on leave", { day, month: tr(MONTH_NAMES[month]), count: people })
              : `${day} ${tr(MONTH_NAMES[month])}`;
            return (
              <button key={index} type="button" className={classes} aria-label={label} aria-pressed={iso === selectedIso} onClick={() => onSelect(iso)}>
                <span className="tc-top">
                  <span className="tc-num">{day}</span>
                  {people > 0 && <span className="tc-count">{people}</span>}
                </span>
                {(hasHoliday || hasBirthday) && (
                  <span className="tc-marks" aria-hidden="true">
                    {hasHoliday && <i className="ti ti-flag" style={{ color: "var(--success, #16a34a)" }} />}
                    {hasBirthday && <i className="ti ti-cake" style={{ color: "var(--warn, #f59e0b)" }} />}
                  </span>
                )}
                {away.length > 0 && (
                  <span className="tc-stack">
                    {away.slice(0, FACES_PER_DAY).map(event => (
                      <HolderAvatar key={event.id} name={event.employee_name} photoUrl={event.profile_photo_url} className="tc-face" style={accent(event)} />
                    ))}
                    {away.length > FACES_PER_DAY && <span className="tc-face is-more">+{away.length - FACES_PER_DAY}</span>}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </>
  );
}
