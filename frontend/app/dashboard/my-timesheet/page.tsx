"use client";

// My Timesheet (module 'projects'): fill project-wise hours for a day against the shift that
// applies on it, see the history, and — for reporting managers / HR — approve timesheets.
// The backend validates, scopes and calculates everything; totals here are a live preview.

import { useCallback, useEffect, useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useAnyPermission } from "@/hooks/usePermission";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import {
  ATTENDANCE_LABEL, DAY_TYPE_LABEL, TIMESHEET_STATUS_LABEL, apiError, attendanceBadge, fmtDate, fmtMinutes, parseHours,
  pendingApproverName, previewAttendance, timesheetBadge, timesheetStageLabel, todayIso, type DayView,
} from "@/lib/projects";
import { Info, Table, Td, TimesheetList, rowStyle } from "../projects/_components/ProjectUI";

type Tab = "day" | "history" | "approvals";
interface Row { hours: string; description: string }

function shiftDate(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function MyTimesheetPage() {
  const isHrApprover = useAnyPermission("timesheets.approve", "settings.edit");
  const [tab, setTab] = useState<Tab>("day");
  const [pending, setPending] = useState(0);

  useEffect(() => {
    clientApi.get(API.timesheets.list, { params: { view: "approvals", page_size: 1 } })
      .then(r => setPending(r.data?.data?.count ?? 0)).catch(() => setPending(0));
  }, [tab]);

  const tabBtn = (id: Tab, icon: string, label: string) => (
    <button className={`tab${tab === id ? " active" : ""}`} onClick={() => setTab(id)}>
      <i className={`ti ${icon}`} style={{ marginRight: 5 }} />{label}
    </button>
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">My Timesheet</div>
          <div className="page-sub">Your daily hours by project, based on your shift.</div>
        </div>
      </div>
      <div className="tabs">
        {tabBtn("day", "ti-calendar-event", "My Day")}
        {tabBtn("history", "ti-history", "History")}
        {(pending > 0 || isHrApprover) && tabBtn("approvals", "ti-checklist", `Approvals${pending ? ` (${pending})` : ""}`)}
      </div>
      {tab === "day" && <DayPanel />}
      {tab === "history" && <TimesheetList view="mine" />}
      {tab === "approvals" && <TimesheetList view="approvals" showEmployee />}
    </div>
  );
}

function DayPanel() {
  const { showToast } = useToast();
  const [date, setDate] = useState(todayIso());
  const [day, setDay] = useState<DayView | null>(null);
  const [err, setErr] = useState("");
  const [rows, setRows] = useState<Record<string, Row>>({});
  const [reason, setReason] = useState("");
  const [justification, setJustification] = useState("");
  const [tried, setTried] = useState(false);       // a submit was attempted: show the required-field hints
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    clientApi.get(API.timesheets.day, { params: { date } }).then(r => {
      const d: DayView = r.data.data;
      setDay(d);
      setErr("");
      const next: Record<string, Row> = {};
      for (const e of d.timesheet?.entries ?? []) next[e.project] = { hours: String(Number(e.hours)), description: e.description };
      setRows(next);
      setReason(d.timesheet?.additional_reason ?? "");
      setJustification(d.timesheet?.discrepancy_reason ?? "");
      setTried(false);
    }).catch(e => { setDay(null); setErr(apiError(e, "Could not load this day.")); });
  }, [date]);

  useEffect(() => { load(); }, [load]);

  const ts = day?.timesheet ?? null;
  const editable = !!day && !day.is_future && !day.outside_backdate_limit
    && (!ts || ts.status === "draft" || ts.status === "returned");
  // Projects to show: those open for this date, plus any already on a saved timesheet.
  const projectRows = day ? [
    ...day.projects.map(p => ({ id: p.id, code: p.project_code, name: p.name, open: true })),
    ...(ts?.entries ?? []).filter(e => !day.projects.some(p => p.id === e.project))
      .map(e => ({ id: e.project, code: e.project_code, name: e.project_name, open: false })),
  ] : [];

  const invalid = Object.entries(rows).filter(([, r]) => r.hours.trim() && parseHours(r.hours) === null).map(([id]) => id);
  const total = Object.values(rows).reduce((s, r) => s + (parseHours(r.hours) ?? 0), 0);
  const expected = day?.expected_minutes ?? 0;
  const remaining = Math.max(expected - total, 0);
  const additional = Math.max(total - expected, 0);
  const tooMuch = total > 24 * 60;
  // Live preview of the attendance cross-check; the backend re-checks everything on submit.
  const att = editable ? (day?.attendance ?? null) : null;
  const check = day ? previewAttendance(att, day.day_type, total) : { discrepancy: 0, overTolerance: false, needsJustification: false };
  const missingDesc = Object.entries(rows).filter(([, r]) => r.hours.trim() && !r.description.trim()).map(([id]) => id);
  const attStatus = att ? att.status : (ts?.attendance_status || "");
  const attMinutes = att ? att.minutes : (ts?.attendance_minutes ?? null);
  const discrepancy = att ? check.discrepancy : (ts?.discrepancy_minutes ?? 0);

  const setRow = (id: string, patch: Partial<Row>) =>
    setRows({ ...rows, [id]: { hours: rows[id]?.hours ?? "", description: rows[id]?.description ?? "", ...patch } });

  async function save(submit: boolean) {
    if (!day) return;
    if (submit) {
      setTried(true);
      if (missingDesc.length) { showToast("Describe the work done for every project with hours.", "error"); return; }
      if (check.needsJustification && !justification.trim()) {
        showToast("Provide a justification for the attendance difference before submitting.", "error"); return;
      }
    }
    setBusy(true);
    try {
      const entries = Object.entries(rows).filter(([, r]) => r.hours.trim())
        .map(([project, r]) => ({ project, hours: r.hours.trim(), description: r.description.trim() }));
      const r = await clientApi.put(API.timesheets.day, { date: day.date, entries, additional_reason: reason.trim(),
                                                          discrepancy_reason: justification.trim() });
      if (submit) {
        await clientApi.post(API.timesheets.action(r.data.data.id, "submit"));
        showToast("Timesheet submitted for approval.", "success");
      } else {
        showToast("Draft saved.", "success");
      }
      load();
    } catch (e) {
      showToast(apiError(e, "Could not save the timesheet."), "error");
      load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="card card-body mb-16">
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <button className="btn btn-ghost btn-sm" onClick={() => setDate(shiftDate(date, -1))} aria-label="Previous day"><i className="ti ti-chevron-left" /></button>
          <input type="date" className="field-input" style={{ maxWidth: 170 }} value={date} max={todayIso()}
                 min={day?.earliest_date ?? undefined}
                 onChange={e => e.target.value && setDate(e.target.value)} aria-label="Date" />
          <button className="btn btn-ghost btn-sm" onClick={() => setDate(shiftDate(date, 1))} disabled={date >= todayIso()} aria-label="Next day"><i className="ti ti-chevron-right" /></button>
          {date !== todayIso() && <button className="btn btn-ghost btn-sm" onClick={() => setDate(todayIso())}>Today</button>}
          <div style={{ flex: 1 }} />
          {ts && <span className={`badge ${timesheetBadge(ts.status)}`}>{timesheetStageLabel(ts)}</span>}
        </div>
        {err && <div className="alert alert-error" style={{ marginTop: 10 }}>{err}</div>}
        {day && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 14, marginTop: 14 }}>
            <Info label="Date">{fmtDate(day.date)}</Info>
            <Info label="Day">{DAY_TYPE_LABEL[day.day_type]}{day.holiday_name ? ` — ${day.holiday_name}` : ""}</Info>
            <Info label="Shift">{day.shift_code || "Company working hours"}</Info>
            <Info label="Timing">{day.shift_start && day.shift_end ? `${day.shift_start} – ${day.shift_end}` : "—"}</Info>
            <Info label="Break">{fmtMinutes(day.break_minutes)}</Info>
            <Info label="Expected hours">{fmtMinutes(expected)}</Info>
            <Info label="Attendance hours">{attMinutes !== null ? fmtMinutes(attMinutes) : "—"}</Info>
            <Info label="Logged">{fmtMinutes(total)}</Info>
            <Info label="Remaining">{fmtMinutes(remaining)}</Info>
            <Info label="Additional">{additional ? <span style={{ color: "var(--warn, #b26a00)" }}>{fmtMinutes(additional)}</span> : "—"}</Info>
            <Info label="Attendance discrepancy">{discrepancy ? <span style={{ color: "var(--warn, #b26a00)" }}>{fmtMinutes(discrepancy)}</span> : "—"}</Info>
          </div>
        )}
        {day && attStatus && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12 }}>
            <span className={`badge ${attendanceBadge(attStatus)}`}>{ATTENDANCE_LABEL[attStatus]}</span>
            {att?.work_mode === "wfh" && <span className="badge badge-info">Work from home</span>}
            {att?.corrected && <span className="badge badge-info">Attendance corrected</span>}
            {att && att.punch_in && <span className="text-[12px] text-[var(--on-variant)]">Clock-in {att.punch_in}{att.punch_out ? ` · Clock-out ${att.punch_out}` : ""}</span>}
            {att && att.status === "verified" && att.recorded_minutes !== null && att.minutes !== null && att.recorded_minutes !== att.minutes && (
              <span className="text-[11px] text-[var(--on-variant)]">
                (Attendance page shows {fmtMinutes(att.recorded_minutes)}; timesheets use your shift&apos;s {fmtMinutes(day.break_minutes)} break)
              </span>
            )}
            {!att && ts?.flagged && <span className="badge badge-error">Flagged for review</span>}
            {!additional && !discrepancy && total > 0 && (attStatus === "verified" || attStatus === "not_tracked")
              && <span className="badge badge-success">Within expected hours</span>}
          </div>
        )}
        {day?.outside_backdate_limit && (
          <div className="alert alert-info" style={{ marginTop: 10 }}>
            Timesheets can be filled only from {fmtDate(day.earliest_date)}. Ask your manager if this day needs correcting.
          </div>
        )}
      </div>

      {day && (
        <div className="card card-body mb-16">
          <div style={{ fontWeight: 600, marginBottom: 8 }}>Hours by project</div>
          {ts?.status === "returned" && ts.remarks && <div className="alert alert-warn" style={{ marginBottom: 10 }}>Returned for correction: {ts.remarks}</div>}
          {ts?.status === "rejected" && <div className="alert alert-error" style={{ marginBottom: 10 }}>Rejected{ts.remarks ? `: ${ts.remarks}` : ""}. A rejected timesheet is final.</div>}
          {day.day_type !== "working" && (
            <div className="alert alert-info" style={{ marginBottom: 10 }}>
              {day.day_type === "half_day_leave" ? "Half-day leave: the expected hours are halved." :
                `${DAY_TYPE_LABEL[day.day_type]}: any hours you log count as additional hours and need a reason and approval.`}
            </div>
          )}
          {!projectRows.length && (
            <div style={{ textAlign: "center", padding: "18px 8px" }}>
              <i className="ti ti-briefcase-off" style={{ fontSize: 28, color: "var(--on-variant)" }} />
              <div style={{ fontWeight: 600, marginTop: 6 }}>No project takes your hours on {fmtDate(day.date)}</div>
              {(day.other_assignments ?? []).length > 0 ? (
                <div style={{ display: "inline-block", textAlign: "left", marginTop: 8 }}>
                  {(day.other_assignments ?? []).map(o => (
                    <div key={`${o.project_code}-${o.start_date}`} className="text-[13px]" style={{ padding: "3px 0" }}>
                      <b>{o.project_code}</b> {o.name} —{" "}
                      {o.reason === "starts_later" ? <>your assignment starts on <b>{fmtDate(o.start_date)}</b></>
                        : o.reason === "project_inactive" ? "the project is inactive" : "outside the project's dates"}
                      {o.reason === "starts_later" && (
                        <button className="btn btn-ghost btn-sm" style={{ marginLeft: 6 }} disabled={o.start_date > todayIso()}
                                onClick={() => setDate(o.start_date)}>Go to date</button>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 4 }}>
                  You are not assigned to any project. Ask HR or your manager to assign you.
                </div>
              )}
            </div>
          )}
          {projectRows.length > 0 && <Table head={["Project", "Hours", "Work description *"]}>
            {projectRows.map(p => (
              <tr key={p.id} style={rowStyle}>
                <Td><b>{p.code}</b> {p.name}
                  {!p.open && <div className="text-[11px]" style={{ color: "var(--error)" }}>No longer open for this date — clear it to save.</div>}</Td>
                <Td style={{ width: 130 }}>
                  <input className="field-input" placeholder="e.g. 2.5 or 2:30" value={rows[p.id]?.hours ?? ""} disabled={!editable}
                         onChange={e => setRow(p.id, { hours: e.target.value })} aria-label={`Hours for ${p.code}`}
                         style={invalid.includes(p.id) ? { borderColor: "var(--error)" } : undefined} />
                </Td>
                <Td><input className="field-input" maxLength={1000} value={rows[p.id]?.description ?? ""} disabled={!editable}
                           placeholder="What did you work on?" onChange={e => setRow(p.id, { description: e.target.value })}
                           aria-label={`Description for ${p.code}`}
                           style={tried && missingDesc.includes(p.id) ? { borderColor: "var(--error)" } : undefined} />
                  {tried && missingDesc.includes(p.id) && <div className="text-[11px]" style={{ color: "var(--error)", marginTop: 2 }}>Describe the work done.</div>}</Td>
              </tr>
            ))}
          </Table>}
          {invalid.length > 0 && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 6 }}>Enter hours like 2.5 or 2:30 (more than 0, whole minutes).</div>}
          {tooMuch && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 6 }}>A day has at most 24 hours.</div>}
          {(additional > 0 || reason) && (
            <div className="field-group" style={{ marginTop: 12 }}>
              <label className="field-label" htmlFor="ts-reason">Reason for additional hours {additional > 0 ? "*" : ""}</label>
              <textarea id="ts-reason" className="field-input" rows={2} maxLength={2000} value={reason} disabled={!editable}
                        onChange={e => setReason(e.target.value)} />
              <div className="text-[11px] text-[var(--on-variant)]" style={{ marginTop: 4 }}>
                For project tracking only — this does not change attendance, overtime or payroll.
              </div>
            </div>
          )}
          {editable && att && check.needsJustification && (
            <div className="field-group" style={{ marginTop: 12 }}>
              <div className="alert alert-warn" style={{ marginBottom: 8 }}>
                {att.status === "verified"
                  ? `Your logged project hours exceed your recorded attendance working hours by ${fmtMinutes(check.discrepancy)}. Please provide a justification before submitting.`
                  : `${ATTENDANCE_LABEL[att.status]} for this day. Please provide a justification before submitting.`}
              </div>
              <label className="field-label" htmlFor="ts-just">Attendance justification *</label>
              <textarea id="ts-just" className="field-input" rows={2} maxLength={2000} value={justification}
                        placeholder="e.g. client visit, missed punch, worked from home after hours"
                        onChange={e => setJustification(e.target.value)}
                        style={tried && !justification.trim() ? { borderColor: "var(--error)" } : undefined} />
              <div className="text-[11px] text-[var(--on-variant)]" style={{ marginTop: 4 }}>
                Your manager reviews this with your attendance. It does not change your attendance records.
              </div>
            </div>
          )}
          {editable && att && !check.needsJustification && check.discrepancy > 0 && (
            <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 8 }}>
              {fmtMinutes(check.discrepancy)} above your recorded attendance — within the company tolerance of {fmtMinutes(att.tolerance_minutes)}.
            </div>
          )}
          {editable && att?.status === "unverifiable" && (
            <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 8 }}>
              Attendance cannot be verified automatically for this shift; your manager will review it.
            </div>
          )}
          {day.require_full_hours_to_submit && remaining > 0 && editable && (
            <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 8 }}>
              Your company requires the full expected hours before submitting. You can still save a draft.
            </div>
          )}
          {editable && projectRows.length > 0 && (
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 14 }}>
              <button className="btn btn-ghost" disabled={busy || invalid.length > 0 || tooMuch} onClick={() => save(false)}>Save draft</button>
              <button className="btn btn-filled" onClick={() => save(true)}
                      disabled={busy || invalid.length > 0 || tooMuch || total <= 0 || (additional > 0 && !reason.trim())
                                || (day.require_full_hours_to_submit && remaining > 0)}>
                {busy ? "Saving…" : ts?.status === "returned" ? "Resubmit" : "Submit"}
              </button>
            </div>
          )}
          {ts && !editable && (
            <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 10 }}>
              {ts.status === "submitted" ? `${(ts.approval_level ?? 1) >= 2 ? `Approved at L1${ts.l1_approved_by ? ` by ${ts.l1_approved_by.name}` : ""}. ` : ""}Waiting for ${pendingApproverName(ts)} to approve.${ts.flagged ? " Flagged for review." : ""}` :
                `${TIMESHEET_STATUS_LABEL[ts.status]}${ts.actioned_by ? ` by ${ts.actioned_by.name}` : ""}${ts.remarks ? ` — ${ts.remarks}` : ""}`}
            </div>
          )}
        </div>
      )}

      {day && (
        <div className="card card-body">
          <div style={{ fontWeight: 600, marginBottom: 8 }}>This week</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(80px, 1fr))", gap: 6, overflowX: "auto" }}>
            {day.week.days.map(w => (
              <button key={w.date} className="card" onClick={() => setDate(w.date)} disabled={w.date > todayIso()}
                      style={{ padding: 8, textAlign: "left", border: w.date === date ? "2px solid var(--primary)" : undefined, cursor: "pointer" }}>
                <div className="text-[11px] text-[var(--on-variant)]">
                  {new Date(`${w.date}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "2-digit" })}
                </div>
                <div style={{ fontWeight: 600, fontSize: 13 }}>{fmtMinutes(w.logged_minutes)}</div>
                <div className="text-[11px] text-[var(--on-variant)]">of {fmtMinutes(w.expected_minutes)}</div>
                {w.status && <span className={`badge ${timesheetBadge(w.status)}`} style={{ fontSize: 10 }}>{TIMESHEET_STATUS_LABEL[w.status]}</span>}
              </button>
            ))}
          </div>
          <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 8 }}>
            Week: {fmtMinutes(day.week.logged_minutes)} logged of {fmtMinutes(day.week.expected_minutes)} expected
            {day.week.additional_minutes > 0 && <> · {fmtMinutes(day.week.additional_minutes)} additional</>}
          </div>
        </div>
      )}
    </div>
  );
}
