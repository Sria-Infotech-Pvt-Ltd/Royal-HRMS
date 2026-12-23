"use client";

// One project row of the timesheet grid: the project and its one-click helpers, a cell per day, the row total and an optional Notes row.

import { useT } from "@/hooks/useI18n";
import { cellHours, formatHours, isValidHoursText } from "@/lib/timesheet";
import { isOpenDay } from "@/lib/timesheetTools";
import type { GridLine, TimesheetDay } from "@/types/timesheet";

export interface RowProps {
  line: GridLine; row: number; days: TimesheetDay[]; isReadOnly: boolean; maxNoteLength: number; total: number;
  /** Days of this row with hours but no note: their note box is outlined (and in red once a submit was tried). */
  missingNoteDates: string[]; shouldShowMissing: boolean;
  onKeyDown: (event: React.KeyboardEvent<HTMLInputElement>, row: number, column: number) => void;
  onHoursChange: (lineKey: string, date: string, text: string) => void;
  onNoteChange: (lineKey: string, date: string, text: string) => void;
  onBillableChange: (lineKey: string, isBillable: boolean) => void;
  onUsePunches: (lineKey: string) => void;
  onFillWeekdays: (lineKey: string) => void;
}

export default function TimesheetGridRow({ line, row, days, isReadOnly, maxNoteLength, total, missingNoteDates, shouldShowMissing, onKeyDown, onHoursChange, onNoteChange, onBillableChange, onUsePunches, onFillWeekdays }: RowProps) {
  const t = useT();
  // The work note sits right under the hours, always on screen: a day's hours and what was done are filled in together.
  const hasNotesRow = !isReadOnly || days.some(day => (line.cells[day.date]?.note ?? "") !== "");
  return (
    <>
      <div className="ts-label">
        <strong>{line.project_name}</strong>
        {line.project_code && <div style={{ fontSize: 11, color: "var(--muted)" }}>{line.project_code}</div>}
        <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 11.5, marginTop: 4 }}>
          <input type="checkbox" checked={line.is_billable} disabled={isReadOnly} aria-label={t("{project} is billable", { project: line.project_name })} onChange={event => onBillableChange(line.key, event.target.checked)} />
          {t("Billable")}
        </label>
        {!isReadOnly && (
          <div className="ts-actions">
            <button type="button" className="ts-pill" onClick={() => onUsePunches(line.key)}>{t("Use punch hours")}</button>
            <button type="button" className="ts-pill" onClick={() => onFillWeekdays(line.key)}>{t("Fill 8h weekdays")}</button>
          </div>
        )}
      </div>
      {days.map((day, column) => {
        const entry = line.cells[day.date] ?? { hours: "", note: "" };
        const isInvalid = !isValidHoursText(entry.hours);
        return (
          <div key={day.date} className="ts-cell" data-off={!isOpenDay(day)}>
            <input
              className="ts-input" data-cell={`${row}:${column}`} value={entry.hours} inputMode="decimal" placeholder="0" disabled={isReadOnly || !isOpenDay(day) || (entry.tasks ?? []).length > 0} title={(entry.tasks ?? []).length > 0 ? t("{count} tasks: edit them in the Daily log", { count: entry.tasks?.length ?? 0 }) : undefined} aria-invalid={isInvalid}
              aria-label={t("{project} hours on {date}", { project: line.project_name, date: day.date })} onChange={event => onHoursChange(line.key, day.date, event.target.value)}
              onKeyDown={event => onKeyDown(event, row, column)} onFocus={event => event.target.select()}
            />
          </div>
        );
      })}
      <div className="ts-rowtotal" aria-label={t("{project} total hours", { project: line.project_name })}>{formatHours(total)}</div>
      {hasNotesRow && (
        <>
          <div style={{ padding: "0 16px 8px", fontSize: 11, color: "var(--muted)" }}>
            {t("Work note")}<span aria-hidden="true" style={{ color: "var(--crit)", fontWeight: 700 }}> *</span>
          </div>
          {days.map(day => {
            const entry = line.cells[day.date];
            const isMissing = missingNoteDates.includes(day.date);
            return (
              <div key={day.date} style={{ padding: "0 6px 10px" }}>
                <input
                  className="ts-note" value={entry?.note ?? ""} maxLength={maxNoteLength} disabled={isReadOnly || !day.is_employed}
                  placeholder={isMissing ? t("What did you work on?") : ""} aria-required={cellHours(entry?.hours ?? "") > 0} aria-invalid={isMissing && shouldShowMissing}
                  style={isMissing ? { borderColor: shouldShowMissing ? "var(--crit)" : "var(--warn)" } : undefined}
                  aria-label={t("{project} note on {date}", { project: line.project_name, date: day.date })} onChange={event => onNoteChange(line.key, day.date, event.target.value)}
                />
              </div>
            );
          })}
          <div />
        </>
      )}
    </>
  );
}
