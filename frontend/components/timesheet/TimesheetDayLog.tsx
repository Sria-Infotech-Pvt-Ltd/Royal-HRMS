"use client";

// The daily log: pick a day, see it from clock-in to clock-out (lunch shown apart), and record what was done: hours and a task
// description for each project, against the time actually worked. It edits the same sheet as the week grid, so the two always agree.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import TimesheetDayTimeline from "@/components/timesheet/TimesheetDayTimeline";
import { dailyTotals, dayNumber, formatHours, isValidHoursText } from "@/lib/timesheet";
import { isOpenDay, punchedHours } from "@/lib/timesheetTools";
import type { GridLine, TimesheetDay } from "@/types/timesheet";

interface Props {
  days: TimesheetDay[];
  lines: GridLine[];
  isReadOnly: boolean;
  maxNoteLength: number;
  onHoursChange: (lineKey: string, date: string, text: string) => void;
  onNoteChange: (lineKey: string, date: string, text: string) => void;
  onFillRest: (lineKey: string, date: string, hours: number) => void;
}

function firstDay(days: TimesheetDay[]): string {
  const today = new Date().toLocaleDateString("en-CA");
  return (days.find(day => day.date === today) ?? [...days].reverse().find(day => isOpenDay(day) && day.first_in) ?? days[0]).date;
}

export default function TimesheetDayLog({ days, lines, isReadOnly, maxNoteLength, onHoursChange, onNoteChange, onFillRest }: Props) {
  const t = useT();
  const [selected, setSelected] = useState(() => firstDay(days));
  const day = days.find(item => item.date === selected) ?? days[0];
  const logged = dailyTotals(lines, days.map(item => item.date))[day.date] ?? 0;
  const worked = punchedHours(day);
  const rest = Math.max(0, worked - logged);
  const percent = worked > 0 ? Math.min(100, Math.round((logged / worked) * 100)) : 0;
  const internal = lines.find(line => line.is_internal) ?? lines[0];
  return (
    <section className="ts-daylog">
      <nav className="ts-daychips" aria-label={t("Pick a day")}>
        {days.map(item => (
          <button key={item.date} type="button" className="ts-daychip" aria-current={item.date === day.date ? "date" : undefined} disabled={!item.is_employed} onClick={() => setSelected(item.date)}>
            <small>{item.weekday}</small><b>{dayNumber(item.date)}</b>
            {item.first_in && <span aria-hidden="true" className="ts-dot" style={{ background: "var(--ok)" }} />}
          </button>
        ))}
      </nav>
      <TimesheetDayTimeline day={day} />
      <h3 className="ts-h3">{t("Tasks done today")}</h3>
      {lines.map(line => {
        const entry = line.cells[day.date] ?? { hours: "", note: "" };
        return (
          <div key={line.key} className="ts-task">
            <div className="ts-task-head"><strong>{line.project_name}</strong>{line.project_code && <small>{line.project_code}</small>}</div>
            <input className="ts-input" value={entry.hours} inputMode="decimal" placeholder="0" disabled={isReadOnly || !isOpenDay(day)} aria-invalid={!isValidHoursText(entry.hours)}
              aria-label={t("{project} hours on {date}", { project: line.project_name, date: day.date })} onChange={event => onHoursChange(line.key, day.date, event.target.value)} />
            <textarea className="ts-textarea" rows={2} value={entry.note} maxLength={maxNoteLength} placeholder={t("What did you work on?")} disabled={isReadOnly || !day.is_employed}
              aria-label={t("{project} note on {date}", { project: line.project_name, date: day.date })} onChange={event => onNoteChange(line.key, day.date, event.target.value)} />
          </div>
        );
      })}
      <div className="ts-reconcile">
        <div className="ts-bar" aria-hidden="true"><i style={{ width: `${percent}%` }} /></div>
        <span>{t("Logged {hours} of {worked} worked", { hours: formatHours(logged), worked: formatHours(worked) })}</span>
        {!isReadOnly && rest > 0 && internal && isOpenDay(day) && (
          <button type="button" className="ts-pill" onClick={() => onFillRest(internal.key, day.date, rest)}>{t("Fill the rest")} ({formatHours(rest)} h)</button>
        )}
      </div>
    </section>
  );
}
