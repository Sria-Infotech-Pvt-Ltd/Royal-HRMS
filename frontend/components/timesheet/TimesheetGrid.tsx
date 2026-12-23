"use client";

// The week as a spreadsheet: one row per project (plus Internal work), one column per day, hours typed straight into the cells.
// Arrow keys, Enter and Tab move between cells. Under the grid: what attendance recorded from punches that day, and the day totals,
// coloured by how the day reads (empty, short of a working day, fine, long). Each editable row has one-click helpers and a work-note box under every day.

import { useRef } from "react";
import { useT } from "@/hooks/useI18n";
import { dayChipLabel, dayNumber, daysMissingNote, formatHours, dailyTotals, lineTotal, weekTotal } from "@/lib/timesheet";
import GridRow from "@/components/timesheet/TimesheetGridRow";
import { dayState, punchedHours, type DayState } from "@/lib/timesheetTools";
import type { GridLine, TimesheetDay, TimesheetLimits } from "@/types/timesheet";

interface Props {
  days: TimesheetDay[];
  lines: GridLine[];
  limits: TimesheetLimits;
  isReadOnly: boolean;
  /** Set once a submit was tried: rows with days missing a note open their Notes row. */
  shouldShowMissingNotes?: boolean;
  onHoursChange: (lineKey: string, date: string, text: string) => void;
  onNoteChange: (lineKey: string, date: string, text: string) => void;
  onBillableChange: (lineKey: string, isBillable: boolean) => void;
  onUsePunches: (lineKey: string) => void;
  onFillWeekdays: (lineKey: string) => void;
}

const STATE_COLOUR: Record<DayState, string> = {
  off: "var(--muted)", empty: "var(--muted)", under: "var(--warn)", ok: "var(--ok)", over: "var(--warn)", too_much: "var(--crit)",
};
const ARROWS: Record<string, [number, number]> = { ArrowUp: [-1, 0], ArrowDown: [1, 0], Enter: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };

function columns(dayCount: number): string {
  return `minmax(190px, 1.5fr) repeat(${dayCount}, minmax(72px, 1fr)) 72px`;
}

export default function TimesheetGrid({ days, lines, limits, isReadOnly, shouldShowMissingNotes = false, onHoursChange, onNoteChange, onBillableChange, onUsePunches, onFillWeekdays }: Props) {
  const t = useT();
  const root = useRef<HTMLDivElement>(null);
  const dates = days.map(day => day.date);
  const totals = dailyTotals(lines, dates);

  function move(event: React.KeyboardEvent<HTMLInputElement>, row: number, column: number) {
    const step = ARROWS[event.key];
    if (!step || event.shiftKey) return;
    const target = root.current?.querySelector<HTMLInputElement>(`input[data-cell="${row + step[0]}:${column + step[1]}"]:not(:disabled)`);
    if (!target) return;
    event.preventDefault();
    target.focus();
    target.select();
  }

  const todayIso = new Date().toLocaleDateString("en-CA");
  return (
    <div ref={root} role="group" aria-label={t("Hours by project and day")} className="ts-grid">
      <div className="ts-grid-in" style={{ gridTemplateColumns: columns(days.length) }}>
        <div className="ts-corner">{t("Project")}</div>
        {days.map(day => {
          const chip = dayChipLabel(day);
          return (
            <div key={day.date} className="ts-day" data-today={day.date === todayIso} data-off={!!chip || !day.is_employed} style={{ opacity: day.is_employed ? 1 : 0.6 }}>
              <small>{day.weekday}</small>
              <b>{dayNumber(day.date)}</b>
              <div style={{ minHeight: 18 }}>{chip && <span className="chip warn">{t(chip)}</span>}</div>
            </div>
          );
        })}
        <div className="ts-corner" style={{ textAlign: "center" }}>{t("Total")}</div>

        {lines.map((line, row) => (
          <GridRow
            key={line.key} line={line} row={row} days={days} isReadOnly={isReadOnly} maxNoteLength={limits.max_note_length}
            total={lineTotal(line, dates)}
            missingNoteDates={isReadOnly ? [] : daysMissingNote(line, dates)} shouldShowMissing={shouldShowMissingNotes}
            onKeyDown={move} onHoursChange={onHoursChange} onNoteChange={onNoteChange} onBillableChange={onBillableChange}
            onUsePunches={onUsePunches} onFillWeekdays={onFillWeekdays}
          />
        ))}

        <div className="ts-foot">{t("From attendance punches")}</div>
        {days.map(day => (
          <div key={day.date} className="ts-punch" title={t("Hours recorded by attendance punches")}>
            {day.attendance_minutes > 0 ? <span><i className="ti ti-fingerprint" aria-hidden="true" />{t("{hours} h", { hours: formatHours(punchedHours(day)) })}</span> : "–"}
          </div>
        ))}
        <div className="ts-punch" />

        <div className="ts-total-label">{t("Day total")}</div>
        {days.map(day => {
          const state = dayState(day, totals[day.date], limits);
          const share = Math.min(100, Math.round((totals[day.date] / 8) * 100));
          return (
            <div key={day.date} className="ts-total" data-testid={`day-total-${day.date}`} data-state={state} style={{ color: STATE_COLOUR[state] }}>
              <b>{formatHours(totals[day.date])}</b>
              <div className="ts-bar" aria-hidden="true"><i style={{ width: `${share}%` }} /></div>
            </div>
          );
        })}
        <div className="ts-week-total" data-testid="week-total">{formatHours(weekTotal(lines, dates))}</div>
      </div>
    </div>
  );
}
