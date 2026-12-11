"use client";

// The week as a spreadsheet: one row per project (plus Internal work), one column per day, hours typed straight into the cells.
// Arrow keys, Enter and Tab move between cells. Under the grid: what attendance recorded from punches that day, and the day totals,
// coloured by how the day reads (empty, short of a working day, fine, long). Each editable row has one-click helpers and a Notes row.

import { useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { dayChipLabel, dayNumber, formatHours, isValidHoursText, dailyTotals, lineTotal, weekTotal } from "@/lib/timesheet";
import { dayState, isOpenDay, punchedHours, type DayState } from "@/lib/timesheetTools";
import type { GridLine, TimesheetDay, TimesheetLimits } from "@/types/timesheet";

interface Props {
  days: TimesheetDay[];
  lines: GridLine[];
  limits: TimesheetLimits;
  isReadOnly: boolean;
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
  return `minmax(170px, 1.4fr) repeat(${dayCount}, minmax(64px, 1fr)) 64px`;
}

export default function TimesheetGrid({ days, lines, limits, isReadOnly, onHoursChange, onNoteChange, onBillableChange, onUsePunches, onFillWeekdays }: Props) {
  const t = useT();
  const root = useRef<HTMLDivElement>(null);
  const [notesOpen, setNotesOpen] = useState<Record<string, boolean>>({});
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

  return (
    <div ref={root} role="group" aria-label={t("Hours by project and day")} style={{ overflowX: "auto", border: "1px solid var(--line)", borderRadius: 12, background: "var(--surface)" }}>
      <div style={{ minWidth: 760, display: "grid", gridTemplateColumns: columns(days.length) }}>
        <div style={{ padding: "10px 12px", fontSize: 11, fontWeight: 700, color: "var(--muted)" }}>{t("Project")}</div>
        {days.map(day => {
          const chip = dayChipLabel(day);
          return (
            <div key={day.date} style={{ padding: "8px 4px", textAlign: "center", opacity: day.is_employed ? 1 : 0.55, background: chip ? "var(--surface-2, transparent)" : undefined }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--muted)" }}>{day.weekday} {dayNumber(day.date)}</div>
              <div style={{ minHeight: 18 }}>{chip && <span className="chip warn" style={{ fontSize: 9.5 }}>{t(chip)}</span>}</div>
            </div>
          );
        })}
        <div style={{ padding: "10px 8px", fontSize: 11, fontWeight: 700, color: "var(--muted)", textAlign: "right" }}>{t("Total")}</div>

        {lines.map((line, row) => (
          <GridRow
            key={line.key} line={line} row={row} days={days} isReadOnly={isReadOnly} maxNoteLength={limits.max_note_length}
            isNotesOpen={!!notesOpen[line.key]} total={lineTotal(line, dates)}
            onToggleNotes={() => setNotesOpen(open => ({ ...open, [line.key]: !open[line.key] }))}
            onKeyDown={move} onHoursChange={onHoursChange} onNoteChange={onNoteChange} onBillableChange={onBillableChange}
            onUsePunches={onUsePunches} onFillWeekdays={onFillWeekdays}
          />
        ))}

        <div style={{ padding: "8px 12px", fontSize: 12, color: "var(--muted)", borderTop: "1px dashed var(--line-soft)" }}>{t("From attendance punches")}</div>
        {days.map(day => (
          <div key={day.date} style={{ padding: "8px 4px", textAlign: "center", fontSize: 12, color: "var(--muted)", borderTop: "1px dashed var(--line-soft)" }} title={t("Hours recorded by attendance punches")}>
            {day.attendance_minutes > 0 ? t("{hours} h", { hours: formatHours(punchedHours(day)) }) : "–"}
          </div>
        ))}
        <div style={{ borderTop: "1px dashed var(--line-soft)" }} />

        <div style={{ padding: "10px 12px", fontSize: 12.5, fontWeight: 700, borderTop: "1px solid var(--line)" }}>{t("Day total")}</div>
        {days.map(day => {
          const state = dayState(day, totals[day.date], limits);
          return (
            <div key={day.date} data-testid={`day-total-${day.date}`} data-state={state} style={{ padding: "10px 4px", textAlign: "center", fontWeight: 700, fontSize: 14, color: STATE_COLOUR[state], borderTop: "1px solid var(--line)" }}>
              {formatHours(totals[day.date])}
            </div>
          );
        })}
        <div data-testid="week-total" style={{ padding: "10px 8px", textAlign: "right", fontWeight: 800, fontSize: 14, borderTop: "1px solid var(--line)" }}>{formatHours(weekTotal(lines, dates))}</div>
      </div>
    </div>
  );
}

interface RowProps {
  line: GridLine; row: number; days: TimesheetDay[]; isReadOnly: boolean; maxNoteLength: number; isNotesOpen: boolean; total: number;
  onToggleNotes: () => void;
  onKeyDown: (event: React.KeyboardEvent<HTMLInputElement>, row: number, column: number) => void;
  onHoursChange: Props["onHoursChange"]; onNoteChange: Props["onNoteChange"]; onBillableChange: Props["onBillableChange"];
  onUsePunches: Props["onUsePunches"]; onFillWeekdays: Props["onFillWeekdays"];
}

function GridRow({ line, row, days, isReadOnly, maxNoteLength, isNotesOpen, total, onToggleNotes, onKeyDown, onHoursChange, onNoteChange, onBillableChange, onUsePunches, onFillWeekdays }: RowProps) {
  const t = useT();
  const cell = { borderTop: "1px solid var(--line-soft)" } as const;
  return (
    <>
      <div style={{ ...cell, padding: "10px 12px", minWidth: 0 }}>
        <div style={{ fontWeight: 700, fontSize: 13, color: "var(--ink)" }}>{line.project_name}</div>
        {line.project_code && <div style={{ fontSize: 11, color: "var(--muted)" }}>{line.project_code}</div>}
        <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 11.5, marginTop: 4 }}>
          <input type="checkbox" checked={line.is_billable} disabled={isReadOnly} aria-label={t("{project} is billable", { project: line.project_name })} onChange={event => onBillableChange(line.key, event.target.checked)} />
          {t("Billable")}
        </label>
        {!isReadOnly && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
            <button type="button" className="rvbtn ghost" style={{ fontSize: 11 }} onClick={() => onUsePunches(line.key)}>{t("Use punch hours")}</button>
            <button type="button" className="rvbtn ghost" style={{ fontSize: 11 }} onClick={() => onFillWeekdays(line.key)}>{t("Fill 8h weekdays")}</button>
            <button type="button" className="rvbtn ghost" style={{ fontSize: 11 }} aria-expanded={isNotesOpen} aria-label={t("Notes for {project}", { project: line.project_name })} onClick={onToggleNotes}>{t("Notes")}</button>
          </div>
        )}
      </div>
      {days.map((day, column) => {
        const entry = line.cells[day.date] ?? { hours: "", note: "" };
        const isInvalid = !isValidHoursText(entry.hours);
        return (
          <div key={day.date} style={{ ...cell, padding: 6, opacity: day.is_employed ? 1 : 0.55 }}>
            <input
              data-cell={`${row}:${column}`} value={entry.hours} inputMode="decimal" placeholder="0" disabled={isReadOnly || !isOpenDay(day)} aria-invalid={isInvalid}
              aria-label={t("{project} hours on {date}", { project: line.project_name, date: day.date })} onChange={event => onHoursChange(line.key, day.date, event.target.value)}
              onKeyDown={event => onKeyDown(event, row, column)} onFocus={event => event.target.select()}
              style={{ width: "100%", height: 36, textAlign: "center", borderRadius: 8, fontSize: 13.5, fontWeight: 600, border: `1px solid ${isInvalid ? "var(--crit)" : "var(--line)"}`, background: isOpenDay(day) ? "var(--surface)" : "transparent", color: "var(--ink)" }}
            />
          </div>
        );
      })}
      <div style={{ ...cell, padding: "10px 8px", textAlign: "right", fontWeight: 700 }} aria-label={t("{project} total hours", { project: line.project_name })}>{formatHours(total)}</div>
      {isNotesOpen && (
        <>
          <div style={{ padding: "0 12px 8px", fontSize: 11, color: "var(--muted)" }}>{t("Notes")}</div>
          {days.map(day => (
            <div key={day.date} style={{ padding: "0 6px 8px" }}>
              <input
                value={line.cells[day.date]?.note ?? ""} maxLength={maxNoteLength} placeholder={t("note")} disabled={isReadOnly || !day.is_employed}
                aria-label={t("{project} note on {date}", { project: line.project_name, date: day.date })} onChange={event => onNoteChange(line.key, day.date, event.target.value)}
                style={{ width: "100%", height: 30, borderRadius: 8, fontSize: 11.5, border: "1px solid var(--line)", background: "var(--surface)", color: "var(--ink)", padding: "0 6px" }}
              />
            </div>
          ))}
          <div />
        </>
      )}
    </>
  );
}
