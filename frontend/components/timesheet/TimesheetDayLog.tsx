"use client";

// The daily log: pick a day, see it from clock-in to clock-out (lunch shown apart), and record what was done: hours and a task
// description for each project, against the time actually worked. It edits the same sheet as the week grid, so the two always agree.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import TimesheetDayTimeline from "@/components/timesheet/TimesheetDayTimeline";
import { cellHours, dailyTotals, dayNumber, formatHours, isValidHoursText } from "@/lib/timesheet";
import { isOpenDay, punchedHours } from "@/lib/timesheetTools";
import type { GridLine, TimesheetDay, TimesheetTaskItem } from "@/types/timesheet";

interface Props {
  days: TimesheetDay[];
  lines: GridLine[];
  isReadOnly: boolean;
  maxNoteLength: number;
  onHoursChange: (lineKey: string, date: string, text: string) => void;
  onNoteChange: (lineKey: string, date: string, text: string) => void;
  onFillRest: (lineKey: string, date: string, hours: number) => void;
  /** Replace the day's task list for one row; the day's hours then follow the tasks. */
  onTasksChange: (lineKey: string, date: string, tasks: TimesheetTaskItem[]) => void;
}

function firstDay(days: TimesheetDay[]): string {
  const today = new Date().toLocaleDateString("en-CA");
  return (days.find(day => day.date === today) ?? [...days].reverse().find(day => isOpenDay(day) && day.first_in) ?? days[0]).date;
}

export default function TimesheetDayLog({ days, lines, isReadOnly, maxNoteLength, onHoursChange, onNoteChange, onFillRest, onTasksChange }: Props) {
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
        const tasks = entry.tasks ?? [];
        const isLocked = isReadOnly || !isOpenDay(day);
        const change = (index: number, patch: Partial<TimesheetTaskItem>) => onTasksChange(line.key, day.date, tasks.map((task, at) => (at === index ? { ...task, ...patch } : task)));
        // The first task of a day that already has plain hours or a note carries them over, so nothing typed is lost.
        const addTask = () => onTasksChange(line.key, day.date, tasks.length > 0 ? [...tasks, { hours: "", description: "" }]
          : [...(entry.hours || entry.note ? [{ hours: entry.hours, description: entry.note }] : []), { hours: "", description: "" }]);
        return (
          <section key={line.key} className="ts-task">
            <header className="ts-task-head">
              <span className="ts-task-icon" aria-hidden="true"><i className={`ti ${line.is_internal ? "ti-building" : "ti-briefcase"}`} /></span>
              <div><strong>{line.project_name}</strong>{line.project_code && <small>{line.project_code}</small>}</div>
              <b className="ts-task-sum">{formatHours(cellHours(entry.hours))} h</b>
            </header>
            <div className="ts-tasklist">
              {tasks.length === 0 ? (
                <div className="ts-taskrow plain">
                  <input className="ts-hours" value={entry.hours} inputMode="decimal" placeholder="0" disabled={isLocked} aria-invalid={!isValidHoursText(entry.hours)}
                    aria-label={t("{project} hours on {date}", { project: line.project_name, date: day.date })} onChange={event => onHoursChange(line.key, day.date, event.target.value)} />
                  <input className="ts-desc" value={entry.note} maxLength={maxNoteLength} placeholder={t("What did you work on? *")} disabled={isReadOnly || !day.is_employed}
                    aria-label={t("{project} note on {date}", { project: line.project_name, date: day.date })} onChange={event => onNoteChange(line.key, day.date, event.target.value)} />
                </div>
              ) : tasks.map((task, index) => (
                <div key={index} className="ts-taskrow">
                  <input className="ts-hours" value={task.hours} inputMode="decimal" placeholder="0" disabled={isLocked} aria-invalid={!isValidHoursText(task.hours)}
                    aria-label={t("Task {number} hours", { number: index + 1 })} onChange={event => change(index, { hours: event.target.value })} />
                  <input className="ts-desc" value={task.description} maxLength={300} placeholder={t("What did you work on? *")} disabled={isLocked}
                    aria-label={t("Describe the task {number}", { number: index + 1 })} onChange={event => change(index, { description: event.target.value })} />
                  {!isLocked && <button type="button" className="ts-x" aria-label={t("Remove task {number}", { number: index + 1 })} onClick={() => onTasksChange(line.key, day.date, tasks.filter((_, at) => at !== index))}><i className="ti ti-x" aria-hidden="true" /></button>}
                </div>
              ))}
            </div>
            {!isLocked && <button type="button" className="ts-add" onClick={addTask}><i className="ti ti-plus" aria-hidden="true" /> {t("Add task")}</button>}
          </section>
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
