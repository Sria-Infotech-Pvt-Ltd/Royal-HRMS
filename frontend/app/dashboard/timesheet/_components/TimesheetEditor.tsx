"use client";

// The editable week: holds what the person has typed, and offers Save draft / Submit (Resubmit after a send-back).
// The parent re-creates this component (by key) whenever the server hands back a new version of the sheet, so the grid
// always starts from what is saved. The server remains the judge of every rule; this only blocks hours that are not
// quarter-hour numbers, so a typo never reaches it.

import { useT } from "@/hooks/useI18n";
import { useMemo, useState } from "react";
import TimesheetGrid from "@/components/timesheet/TimesheetGrid";
import TimesheetProgress from "@/components/timesheet/TimesheetProgress";
import TimesheetDayLog from "@/components/timesheet/TimesheetDayLog";
import TimesheetToolbar from "@/components/timesheet/TimesheetToolbar";
import { useCopyLastWeek } from "@/hooks/useCopyLastWeek";
import { useTimesheetAutosave } from "@/hooks/useTimesheetAutosave";
import { clearHours, copyLastWeek, fillWorkingDays, fillFromPunches } from "@/lib/timesheetTools";
import TimesheetHistory from "@/components/timesheet/TimesheetHistory";
import TimesheetIssuesPanel from "@/components/timesheet/TimesheetIssuesPanel";
import { billableTotal, cellHours, missingNoteCount, formatHours, hasInvalidCells, toGridLines, toSavePayload, weekTotal } from "@/lib/timesheet";
import type { GridLine, TimesheetSavePayload, TimesheetWeekView } from "@/types/timesheet";

interface Props {
  view: TimesheetWeekView;
  /** Looking at someone else's workspace: show the sheet but allow no changes at all. */
  isReadOnly?: boolean;
  isSaving: boolean;
  isSubmitting: boolean;
  problems: string[];
  /** `isQuiet` is an autosave: write the draft, nothing else. */
  onSave: (payload: TimesheetSavePayload, isQuiet?: boolean) => Promise<boolean>;
  onSubmit: () => Promise<boolean>;
}

function Banner({ tone, children }: { tone: "crit" | "warn" | "ok"; children: React.ReactNode }) {
  return (
    <div role="status" className="ts-banner" data-tone={tone}>
      {children}
    </div>
  );
}

function StatusBanner({ view }: { view: TimesheetWeekView }) {
  const t = useT();
  if (view.status === "returned" && view.return_reason) {
    return <Banner tone="crit"><b>{t("Sent back for changes:")}</b> {view.return_reason}. {t("Fix the hours and resubmit.")}</Banner>;
  }
  if (view.status === "submitted") return <Banner tone="warn">{view.approver ? t("Waiting for approval from {name}.", { name: view.approver.name }) : t("Waiting for approval.")} {t("You cannot edit it meanwhile.")}</Banner>;
  if (view.status === "approved") return <Banner tone="ok">{view.decided_by ? t("Approved by {name}.", { name: view.decided_by.name }) : t("Approved.")} {t("This timesheet is locked.")}</Banner>;
  return null;
}

export default function TimesheetEditor({ view, isReadOnly: isViewOnly = false, isSaving, isSubmitting, problems, onSave, onSubmit }: Props) {
  const t = useT();
  const savedLines = useMemo(() => toGridLines(view.lines), [view.lines]);
  const dates = view.days.map(day => day.date);
  // A brand-new empty draft starts with the hours attendance already recorded (the Internal row), so punches never have to be
  // retyped. It is only a starting point: the cells stay editable, and autosave stores it as a draft like any other edit.
  const [lines, setLines] = useState<GridLine[]>(() => {
    const internal = savedLines.find(line => line.is_internal);
    const isFreshDraft = !isViewOnly && view.is_editable && weekTotal(savedLines, dates) === 0;
    return isFreshDraft && internal ? fillFromPunches(savedLines, view.days, internal.key) : savedLines;
  });
  const [mode, setMode] = useState<"week" | "day">("week");
  const [hasTriedSubmit, setHasTriedSubmit] = useState(false);
  const isReadOnly = isViewOnly || !view.is_editable;
  const isBusy = isSaving || isSubmitting;
  const hasTypo = hasInvalidCells(lines);
  // What the server holds: what the sheet was opened with, moved forward by every autosave since.
  const [savedSnapshot, setSavedSnapshot] = useState(() => JSON.stringify(toSavePayload(savedLines)));
  const snapshot = JSON.stringify(toSavePayload(lines));
  const isChanged = snapshot !== savedSnapshot;
  const saveState = useTimesheetAutosave({
    snapshot, savedSnapshot, isEnabled: !isReadOnly && !isBusy && !hasTypo, onSaved: setSavedSnapshot,
    save: () => onSave(toSavePayload(lines), true),
  });
  const { isCopying, message, copyLastWeek: requestCopy } = useCopyLastWeek(view.week_start, previous => {
    const result = copyLastWeek(lines, view.days, previous);
    setLines(result.lines);
    return result.filled;
  });
  const total = weekTotal(lines, dates);
  const billable = billableTotal(lines, dates);
  const missingNotes = missingNoteCount(lines, dates);

  function update(lineKey: string, change: (line: GridLine) => GridLine) {
    setLines(previous => previous.map(line => (line.key === lineKey ? change(line) : line)));
  }

  async function handleSubmit() {
    setHasTriedSubmit(true);
    if (missingNotes > 0) { setMode("week"); return; }   // the notes rows open and say which days; the server checks the same rule
    if (isChanged && !(await onSave(toSavePayload(lines)))) return;
    setSavedSnapshot(snapshot);
    await onSubmit();
  }

  return (
    <div>
      <StatusBanner view={view} />
      <TimesheetProgress status={view.status} total={total} target={Number(view.limits.weekly_target_hours)} billable={billable} saveState={saveState} isReadOnly={isReadOnly} />
      {!isReadOnly && (
        <Banner tone={hasTriedSubmit && missingNotes > 0 ? "crit" : "warn"}>
          <b><span style={{ color: "var(--crit)" }}>*</span> {t("A work note is needed for every day you log hours.")}</b>{" "}
          {t("It is your day-wise work report: write what you worked on in the note box under each day (or in the Daily log) before you submit.")}
          {missingNotes > 0 && <> <b>{t("{count} day(s) still need a note.", { count: missingNotes })}</b></>}
        </Banner>
      )}
      <div className="ts-switch" role="group" aria-label={t("Timesheet view")}>
        <button type="button" aria-pressed={mode === "week"} onClick={() => setMode("week")}>{t("Week grid")}</button>
        <button type="button" aria-pressed={mode === "day"} onClick={() => setMode("day")}>{t("Daily log")}</button>
      </div>
      {mode === "day" && (
        <TimesheetDayLog
          days={view.days} lines={lines} isReadOnly={isReadOnly} maxNoteLength={view.limits.max_note_length}
          onHoursChange={(key, date, hours) => update(key, line => ({ ...line, cells: { ...line.cells, [date]: { note: line.cells[date]?.note ?? "", hours } } }))}
          onNoteChange={(key, date, note) => update(key, line => ({ ...line, cells: { ...line.cells, [date]: { ...line.cells[date], hours: line.cells[date]?.hours ?? "", note } } }))}
          onTasksChange={(key, date, tasks) => update(key, line => ({ ...line, cells: { ...line.cells, [date]: {
            note: line.cells[date]?.note ?? "", tasks, hours: tasks.length > 0 ? formatHours(tasks.reduce((sum, task) => sum + cellHours(task.hours), 0)) : "" } } }))}
          onFillRest={(key, date, hours) => update(key, line => ({ ...line, cells: { ...line.cells, [date]: { note: line.cells[date]?.note ?? "", hours: formatHours(cellHours(line.cells[date]?.hours ?? "") + hours) } } }))}
        />
      )}
      {mode === "week" && !isReadOnly && <TimesheetToolbar isCopying={isCopying} message={message} onCopyLastWeek={requestCopy} onClear={() => setLines(clearHours)} />}
      {mode === "week" && <TimesheetGrid
        days={view.days} lines={lines} limits={view.limits} isReadOnly={isReadOnly} shouldShowMissingNotes={hasTriedSubmit}
        onHoursChange={(key, date, hours) => update(key, line => ({ ...line, cells: { ...line.cells, [date]: { note: line.cells[date]?.note ?? "", hours } } }))}
        onNoteChange={(key, date, note) => update(key, line => ({ ...line, cells: { ...line.cells, [date]: { hours: line.cells[date]?.hours ?? "", note } } }))}
        onBillableChange={(key, isBillable) => update(key, line => ({ ...line, is_billable: isBillable }))}
        onUsePunches={key => setLines(current => fillFromPunches(current, view.days, key))}
        onFillWeekdays={key => setLines(current => fillWorkingDays(current, view.days, key, 8))}
      />}
      {hasTypo && <p role="alert" style={{ color: "var(--crit)", fontSize: 12.5, margin: "0 2px 8px" }}>{t("Some hours are not valid. Use whole or quarter hours from 0 to 24 (for example 7.5).")}</p>}
      <TimesheetIssuesPanel errors={problems.length > 0 ? problems : view.issues?.errors ?? []} warnings={view.issues?.warnings ?? []} />
      {!isReadOnly && (
        <div className="ts-actionbar">
          <p>
            {t("Week total")} <b>{formatHours(total)}</b> {t("of {hours} target hours (a guide, not a limit)", { hours: formatHours(Number(view.limits.weekly_target_hours)) })}
          </p>
          <div style={{ display: "flex", gap: 10 }}>
          <button type="button" className="rvbtn" disabled={isBusy || hasTypo || !isChanged} onClick={() => onSave(toSavePayload(lines))}>
            {isSaving ? t("Saving…") : t("Save draft")}
          </button>
          <button type="button" className="rvbtn pri" disabled={isBusy || hasTypo} onClick={handleSubmit}>
            {isSubmitting ? t("Submitting…") : view.status === "returned" ? t("Resubmit") : t("Submit for approval")}
          </button>
          </div>
        </div>
      )}
      <h3 style={{ fontSize: 13, margin: "22px 0 8px" }}>{t("History")}</h3>
      <TimesheetHistory events={view.events} />
    </div>
  );
}
