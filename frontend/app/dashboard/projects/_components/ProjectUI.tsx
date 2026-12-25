"use client";

// Shared pieces for the Projects (HR) and My Timesheet pages.

import { useEffect, useState, type ReactNode } from "react";
import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import {
  ATTENDANCE_LABEL, DAY_TYPE_LABEL, TIMESHEET_STATUS_LABEL, apiError, pendingApproverName, timesheetStageLabel, attendanceBadge, fmtDate, fmtMinutes, pageWindow, timesheetBadge,
  type HistoryEntry, type Page, type Timesheet,
} from "@/lib/projects";

const cell = { padding: 10 } as const;
export const rowStyle = { borderBottom: "1px solid var(--outline-v)" } as const;
export const Td = ({ children, style }: { children?: ReactNode; style?: object }) => <td style={{ ...cell, ...style }}>{children}</td>;

export function Table({ head, children, empty }: { head: string[]; children: ReactNode; empty?: string | false }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
        <thead>
          <tr style={{ borderBottom: "2px solid var(--outline-v)", textAlign: "left", color: "var(--on-variant)" }}>
            {head.map(h => <th key={h} style={cell}>{h}</th>)}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
      {empty && <div className="text-[13px] text-[var(--on-variant)] py-6 text-center">{empty}</div>}
    </div>
  );
}

export const PAGE_SIZES = [10, 20, 50] as const;

/** Pager under a list. Without `onSize` it is the plain Previous / Next pager (hidden for one page);
 *  with `onSize` it always shows "Showing a–b of N", numbered pages and a rows-per-page choice. */
export function Pager({ page, count, size, onPage, onSize }: {
  page: number; count: number; size: number; onPage: (p: number) => void; onSize?: (s: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(count / size));
  if (!onSize) {
    if (pages <= 1) return null;
    return (
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", alignItems: "center", marginTop: 10, fontSize: 13 }}>
        <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className="btn btn-ghost btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    );
  }
  if (!count) return null;
  const from = (page - 1) * size + 1;
  const to = Math.min(page * size, count);
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 10, justifyContent: "space-between", alignItems: "center",
                  marginTop: 10, paddingTop: 10, borderTop: "1px solid var(--outline-v)", fontSize: 13 }}>
      <span style={{ color: "var(--on-variant)" }}>Showing {from}–{to} of {count}</span>
      <div style={{ display: "flex", gap: 4, alignItems: "center", flexWrap: "wrap" }}>
        <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">
          <i className="ti ti-chevron-left" /> Prev</button>
        {pageWindow(page, pages).map((p, i) => p === "…"
          ? <span key={`gap${i}`} style={{ padding: "0 4px", color: "var(--on-variant)" }}>…</span>
          : <button key={p} className={`btn btn-sm ${p === page ? "btn-filled" : "btn-ghost"}`} style={{ minWidth: 32 }}
                    aria-current={p === page ? "page" : undefined} onClick={() => p !== page && onPage(p)}>{p}</button>)}
        <button className="btn btn-ghost btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page">
          Next <i className="ti ti-chevron-right" /></button>
        <select className="field-input field-select" style={{ width: "auto", marginLeft: 8, padding: "4px 28px 4px 8px" }}
                value={size} onChange={e => onSize(Number(e.target.value))} aria-label="Rows per page">
          {PAGE_SIZES.map(s => <option key={s} value={s}>{s} / page</option>)}
        </select>
      </div>
    </div>
  );
}

export function Field({ label, id, children, help }: { label: string; id: string; children: ReactNode; help?: string }) {
  return (
    <div className="field-group">
      <label className="field-label" htmlFor={id}>{label}</label>
      {children}
      {help && <div className="text-[11px] text-[var(--on-variant)]" style={{ marginTop: 4 }}>{help}</div>}
    </div>
  );
}

export function Info({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div className="text-[11px] text-[var(--on-variant)]">{label}</div>
      <div style={{ fontWeight: 600, fontSize: 14 }}>{children}</div>
    </div>
  );
}

export function shiftLabel(t: { shift_code: string; shift_start: string | null; shift_end: string | null }): string {
  const time = t.shift_start && t.shift_end ? `${t.shift_start} – ${t.shift_end}` : "—";
  return t.shift_code ? `${t.shift_code} · ${time}` : `Company working hours · ${time}`;
}

/** Timesheet list with filters. `view` is mine | approvals | all (the backend scopes each). */
export function TimesheetList({ view, showEmployee, refreshKey }: {
  view: "mine" | "approvals" | "all"; showEmployee?: boolean; refreshKey?: number;
}) {
  const [f, setF] = useState({ status: "", date_from: "", date_to: "", search: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<Timesheet> | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const params = { view, page, page_size: 20, ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) };
    clientApi.get(API.timesheets.list, { params }).then(r => setData(r.data?.data ?? null)).catch(() => setData(null));
  }, [view, page, f, tick, refreshKey]);

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setPage(1); setF({ ...f, [k]: e.target.value }); };

  return (
    <div className="card card-body">
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
        {showEmployee && <input className="field-input" style={{ maxWidth: 220 }} placeholder="Search employee"
                                value={f.search} onChange={set("search")} aria-label="Search employee" />}
        {view !== "approvals" && (
          <select className="field-input field-select" style={{ maxWidth: 160 }} value={f.status} onChange={set("status")} aria-label="Status">
            <option value="">All statuses</option>
            {Object.entries(TIMESHEET_STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        )}
        <input type="date" className="field-input" style={{ maxWidth: 170 }} value={f.date_from} onChange={set("date_from")} aria-label="From date" />
        <input type="date" className="field-input" style={{ maxWidth: 170 }} value={f.date_to} onChange={set("date_to")} aria-label="To date" />
      </div>
      <Table head={[...(showEmployee ? ["Employee"] : []), "Date", "Day", "Expected", "Logged", "Additional", "Attendance", "Status"]}
             empty={data && !data.results.length ? (view === "approvals" ? "Nothing waiting for your approval." : "No timesheets.") : false}>
        {(data?.results ?? []).map(t => (
          <tr key={t.id} style={{ ...rowStyle, cursor: "pointer" }} onClick={() => setOpen(t.id)}>
            {showEmployee && <Td><div style={{ fontWeight: 600 }}>{t.employee.name}</div>
              <div className="text-[11px] text-[var(--on-variant)]">{[t.employee.employee_id, t.employee.branch].filter(Boolean).join(" · ")}</div></Td>}
            <Td>{fmtDate(t.work_date)}</Td>
            <Td>{DAY_TYPE_LABEL[t.day_type]}</Td>
            <Td>{fmtMinutes(t.expected_minutes)}</Td>
            <Td>{fmtMinutes(t.total_minutes)}</Td>
            <Td>{t.additional_minutes ? <span className="badge badge-warn">{fmtMinutes(t.additional_minutes)}</span> : "—"}</Td>
            <Td>
              {t.attendance_status
                ? <span className={`badge ${attendanceBadge(t.attendance_status)}`} title={ATTENDANCE_LABEL[t.attendance_status]}>
                    {t.attendance_minutes !== null ? fmtMinutes(t.attendance_minutes) : "—"}</span>
                : "—"}
              {t.flagged && <span className="badge badge-error" style={{ marginLeft: 4 }}>Flagged</span>}
            </Td>
            <Td><span className={`badge ${timesheetBadge(t.status)}`}>{timesheetStageLabel(t)}</span></Td>
          </tr>
        ))}
      </Table>
      {data && <Pager page={data.page} count={data.count} size={data.page_size} onPage={setPage} />}
      {open && <TimesheetDetailModal id={open} onClose={() => setOpen(null)} onChanged={() => { setOpen(null); setTick(x => x + 1); }} />}
    </div>
  );
}

/** One timesheet, read-only, with attendance cross-check and the approver / HR actions. */
export function TimesheetDetailModal({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { showToast } = useToast();
  const [t, setT] = useState<Timesheet | null>(null);
  const [remarks, setRemarks] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<HistoryEntry[] | null>(null);

  async function loadHistory() {
    if (history) { setHistory(null); return; }        // toggles
    try {
      const r = await clientApi.get(API.timesheets.history(id));
      setHistory(r.data?.data ?? []);
    } catch (e) {
      showToast(apiError(e, "Could not load the history."), "error");
    }
  }

  useEffect(() => {
    clientApi.get(API.timesheets.detail(id)).then(r => setT(r.data?.data ?? null))
      .catch(e => { showToast(apiError(e, "Could not load the timesheet."), "error"); onClose(); });
  }, [id, onClose, showToast]);

  async function act(action: "approve" | "reject" | "return" | "reopen") {
    if (action !== "approve" && !remarks.trim()) {
      showToast(`Give a reason to ${action === "return" ? "return" : action} this timesheet.`, "error");
      return;
    }
    setBusy(true);
    try {
      const r = await clientApi.post(API.timesheets.action(id, action), { remarks: remarks.trim() });
      showToast(r.data?.message ?? "Saved.", "success");
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Could not save the decision."), "error");
    } finally {
      setBusy(false);
    }
  }

  const now = t?.attendance_now;
  const footer = t?.can_approve ? <>
    <button className="btn btn-ghost" onClick={onClose} disabled={busy}>Close</button>
    <button className="btn btn-outline" onClick={() => act("return")} disabled={busy}>Return for correction</button>
    <button className="btn btn-danger" onClick={() => act("reject")} disabled={busy}>Reject</button>
    <button className="btn btn-filled" onClick={() => act("approve")} disabled={busy}>Approve</button>
  </> : t?.can_reopen ? <>
    <button className="btn btn-ghost" onClick={onClose} disabled={busy}>Close</button>
    <button className="btn btn-outline" onClick={() => act("reopen")} disabled={busy}>Reopen for correction</button>
  </> : <button className="btn btn-ghost" onClick={onClose}>Close</button>;

  return (
    <Modal title="Timesheet" onClose={onClose} size="lg" closeDisabled={busy} footer={footer}>
      {!t ? <div className="text-[13px]">Loading…</div> : (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 12, marginBottom: 14 }}>
            <Info label="Employee">{t.employee.name}</Info>
            <Info label="Date">{fmtDate(t.work_date)}</Info>
            <Info label="Day">{DAY_TYPE_LABEL[t.day_type]}</Info>
            <Info label="Shift">{shiftLabel(t)}</Info>
            <Info label="Break">{fmtMinutes(t.break_minutes)}</Info>
            <Info label="Expected">{fmtMinutes(t.expected_minutes)}</Info>
            <Info label="Attendance hours">{t.attendance_minutes !== null ? fmtMinutes(t.attendance_minutes) : "—"}</Info>
            <Info label="Logged">{fmtMinutes(t.total_minutes)}</Info>
            <Info label="Status"><span className={`badge ${timesheetBadge(t.status)}`}>{timesheetStageLabel(t)}</span></Info>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
            {t.attendance_status && <span className={`badge ${attendanceBadge(t.attendance_status)}`}>{ATTENDANCE_LABEL[t.attendance_status]}</span>}
            {t.flagged && <span className="badge badge-error">Flagged for review</span>}
            {t.additional_minutes > 0 && <span className="badge badge-warn">{fmtMinutes(t.additional_minutes)} additional</span>}
            {t.discrepancy_minutes > 0 && <span className="badge badge-warn">{fmtMinutes(t.discrepancy_minutes)} above attendance</span>}
          </div>
          {now && t.attendance_changed && (
            <div className="alert alert-warn" style={{ marginBottom: 10 }}>
              <b>Attendance changed since submission.</b> Now: {ATTENDANCE_LABEL[now.status]}
              {now.minutes !== null && <> · {fmtMinutes(now.minutes)} worked</>}
              {" · "}discrepancy {fmtMinutes(now.discrepancy_minutes)} (was {fmtMinutes(t.discrepancy_minutes)}).
            </div>
          )}
          <Table head={["Project", "Task", "Hours", "Work description"]} empty={t.entries.length ? false : "No hours entered."}>
            {t.entries.map(e => (
              <tr key={e.id} style={rowStyle}>
                <Td><b>{e.project_code}</b> {e.project_name}</Td>
                <Td>{e.task || "—"}</Td>
                <Td>{fmtMinutes(e.minutes)}</Td>
                <Td>{e.description || "—"}</Td>
              </tr>
            ))}
          </Table>
          {t.additional_minutes > 0 && (
            <div className="alert alert-warn" style={{ marginTop: 12 }}>
              <b>Additional hours ({fmtMinutes(t.additional_minutes)}):</b> {t.additional_reason || "No reason given yet."}
            </div>
          )}
          {t.discrepancy_reason && (
            <div className="alert alert-warn" style={{ marginTop: 8 }}>
              <b>Attendance justification:</b> {t.discrepancy_reason}
            </div>
          )}
          <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 10 }}>
            {t.submitted_at && <>Submitted {fmtDate(t.submitted_at)} · {t.l2_approver ? "L1 approver" : "Approver"}: {t.approver?.name ?? "HR"}</>}
            {t.l2_approver && <> · L2 approver: {t.l2_approver.name}</>}
            {t.l1_approved_by && <> · Approved at L1 by {t.l1_approved_by.name}{t.l1_approved_at ? ` (${fmtDate(t.l1_approved_at)})` : ""}</>}
            {t.status === "submitted" && <> · Waiting for {pendingApproverName(t)}</>}
            {t.actioned_by && <> · {TIMESHEET_STATUS_LABEL[t.status]} by {t.actioned_by.name}</>}
            {t.remarks && <div style={{ marginTop: 4 }}>Reason: {t.remarks}</div>}
          </div>
          {t.can_view_history && (
            <div style={{ marginTop: 12 }}>
              <button className="btn btn-ghost btn-sm" onClick={loadHistory}>
                <i className="ti ti-history" /> {history ? "Hide history" : "View history"}
              </button>
              {history && <HistoryList rows={history} />}
            </div>
          )}
          {(t.can_approve || t.can_reopen) && (
            <div className="field-group" style={{ marginTop: 12 }}>
              <label className="field-label" htmlFor="ts-remarks">
                {t.can_approve ? "Remarks (required to return or reject)" : "Reason for reopening *"}
              </label>
              <textarea id="ts-remarks" className="field-input" rows={2} maxLength={2000} value={remarks}
                        onChange={e => setRemarks(e.target.value)} />
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

const entriesText = (rows?: { project: string; task?: string; minutes: number }[]) =>
  (rows ?? []).map(e => `${e.project}${e.task ? ` (${e.task})` : ""} ${fmtMinutes(e.minutes)}`).join(", ");

/** Audit trail of one timesheet (read from the existing audit log). */
function HistoryList({ rows }: { rows: HistoryEntry[] }) {
  if (!rows.length) return <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 6 }}>No history yet.</div>;
  return (
    <div style={{ marginTop: 8, borderLeft: "2px solid var(--outline-v)", paddingLeft: 12 }}>
      {rows.map((h, i) => (
        <div key={i} style={{ marginBottom: 10, fontSize: 13 }}>
          <div><b>{h.label}</b> <span className="text-[11px] text-[var(--on-variant)]">
            {new Date(h.at).toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })}
            {h.by ? ` · ${h.by.name}` : ""}</span></div>
          {h.reason && <div>Reason: {h.reason}</div>}
          {h.entries && <div className="text-[12px]">Hours: {entriesText(h.entries)} (total {fmtMinutes(h.total_minutes ?? 0)})</div>}
          {h.previous_entries && <div className="text-[12px] text-[var(--on-variant)]">Before correction: {entriesText(h.previous_entries)}</div>}
          {!!h.additional_minutes && <div className="text-[12px]">Additional {fmtMinutes(h.additional_minutes)}: {h.additional_reason}</div>}
          {!!h.discrepancy_minutes && <div className="text-[12px]">Above attendance by {fmtMinutes(h.discrepancy_minutes)}{h.discrepancy_reason ? `: ${h.discrepancy_reason}` : ""}</div>}
          {!h.discrepancy_minutes && h.discrepancy_reason && <div className="text-[12px]">Attendance justification: {h.discrepancy_reason}</div>}
          {h.previous_approval && <div className="text-[12px] text-[var(--on-variant)]">
            Previously approved{h.previous_approval.approved_at ? ` on ${fmtDate(h.previous_approval.approved_at)}` : ""} ({fmtMinutes(h.previous_approval.total_minutes)})</div>}
        </div>
      ))}
    </div>
  );
}
