"use client";

// Payroll Run → Payroll Days: per employee, the days the run will pay — the
// attendance calculation, or LOP / pay days entered by HR (manual or Excel
// import), which replace the attendance LOP for this run only. Attendance
// records are never changed. Saving after attendance approval resets the
// approvals (the server does this); every change needs a reason and is audited.

import { useMemo, useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { downloadBlobFile } from "@/lib/downloadFile";
import { checkImportFile } from "@/lib/assetImport";
import Modal from "@/components/Modal";
import { SALARY_DAYS_BASIS_LABELS, type SalaryDaysBasis } from "@/types/payroll";

export interface PayrollDaysRow {
  employee_uuid: string;
  employee_id: string;
  full_name: string;
  branch: string;
  salary_days_basis: SalaryDaysBasis;
  salary_days: string;
  calendar_days: number;
  not_employed_days: string;
  eligible_days: string;
  working_days: number;
  attendance_available: "none" | "partial" | "recorded";
  attendance_lop_days: string;
  override: {
    entered_as: "lop_days" | "pay_days"; entered_value: string; reason: string;
    source: "manual" | "import"; updated_at: string; updated_by: string | null;
  } | null;
  override_problem: string | null;
  payroll_lop_days: string | null;
  pay_days: string | null;
  lop_deducted: boolean;
  source: "attendance" | "manual" | "import";
}

interface DaysList {
  results: PayrollDaysRow[];
  editable: boolean;
  lock_reason: string | null;
  cycle_start: string;
  cycle_end: string;
}

interface ImportRow {
  row: number; employee_code: string; name: string; entered_as: string | null; value: string | null;
  reason: string; status: "ready" | "no_change" | "error"; message: string;
}
interface ImportResult {
  summary: { ready: number; no_change: number; error: number };
  rows: ImportRow[];
  imported?: number;
  approvals_reset?: boolean;
}

const MIN_REASON = 10;
const SOURCE_LABELS = { attendance: "Attendance", manual: "Manual", import: "Excel import" } as const;

function apiMessage(err: unknown, fallback: string): string {
  return (err as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback;
}

const n = (v: unknown) => {
  const x = Number(v ?? 0);
  return Number.isFinite(x) ? x : 0;
};

/** Valid day value: ≥ 0, whole or half days, not above the eligible days. */
export function checkDays(raw: string, eligible: number): string | null {
  if (raw.trim() === "") return "Enter a number of days.";
  const v = Number(raw);
  if (!Number.isFinite(v)) return "Enter a number.";
  if (v < 0) return "Cannot be negative.";
  if (Math.round(v * 2) !== v * 2) return "Use whole or half days (e.g. 2 or 2.5).";
  if (v > eligible) return `Cannot exceed the eligible days (${eligible}).`;
  return null;
}

function EditDaysModal({ cycleId, row, onClose, onSaved }: {
  cycleId: string; row: PayrollDaysRow; onClose: () => void; onSaved: (message: string) => void;
}) {
  const eligible = n(row.eligible_days);
  const [mode, setMode] = useState<"lop_days" | "pay_days">(row.override?.entered_as ?? "lop_days");
  const [value, setValue] = useState(row.override?.entered_value ?? row.attendance_lop_days);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const problem = checkDays(value, eligible);
  const lop = problem ? null : mode === "lop_days" ? Number(value) : eligible - Number(value);
  const reasonOk = reason.trim().length >= MIN_REASON;

  async function save() {
    setBusy(true); setErr(null);
    try {
      const { data } = await clientApi.put(API.payroll.payrollDaysDetail(cycleId, row.employee_uuid),
        { [mode]: value, reason: reason.trim() });
      onSaved(data.message);
    } catch (e) {
      setErr(apiMessage(e, "Could not save the payroll days."));
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    setBusy(true); setErr(null);
    try {
      const { data } = await clientApi.delete(API.payroll.payrollDaysDetail(cycleId, row.employee_uuid),
        { data: { reason: reason.trim() } });
      onSaved(data.message);
    } catch (e) {
      setErr(apiMessage(e, "Could not reset the payroll days."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={<><i className="ti ti-calendar-stats" style={{ marginRight: 8 }} />Payroll days — {row.full_name} ({row.employee_id})</>}
      onClose={onClose}
      closeDisabled={busy}
      footer={
        <>
          {row.override && (
            <button className="btn btn-ghost" style={{ marginRight: "auto" }} onClick={reset} disabled={busy || !reasonOk}
              title={reasonOk ? undefined : `Enter a reason (at least ${MIN_REASON} characters)`}>
              <i className="ti ti-arrow-back-up" /> Reset to attendance
            </button>
          )}
          <button className="btn btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn btn-filled" onClick={save} disabled={busy || !!problem || !reasonOk}>
            {busy ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 13 }}>
        <div style={{ color: "var(--on-variant)", lineHeight: 1.5 }}>
          {SALARY_DAYS_BASIS_LABELS[row.salary_days_basis] ?? row.salary_days_basis}: {row.salary_days} days
          {n(row.not_employed_days) > 0 && <> · not employed {row.not_employed_days}</>} · eligible <strong>{row.eligible_days}</strong>.
          {" "}Attendance LOP: <strong>{row.attendance_lop_days}</strong>. The value you enter replaces the attendance LOP for
          this run only — attendance records are not changed.
        </div>
        <div style={{ display: "flex", gap: 8 }} role="radiogroup" aria-label="Enter as">
          {(["lop_days", "pay_days"] as const).map(m => (
            <button key={m} type="button" role="radio" aria-checked={mode === m}
              className={`btn btn-sm ${mode === m ? "btn-filled" : "btn-outline"}`} onClick={() => setMode(m)}>
              {m === "lop_days" ? "LOP days (NCP)" : "Pay days"}
            </button>
          ))}
        </div>
        <label className="field">
          <span className="field-label">{mode === "lop_days" ? "LOP days" : "Pay days"}</span>
          <input className="field-input" type="number" min={0} step={0.5} max={eligible} value={value}
            onChange={e => setValue(e.target.value)} />
          {problem
            ? <span style={{ color: "var(--error)", fontSize: 12 }}>{problem}</span>
            : <span style={{ color: "var(--on-variant)", fontSize: 12 }}>
                LOP {lop} · pay days {row.lop_deducted ? eligible - (lop ?? 0) : eligible}
                {!row.lop_deducted && " (this branch records LOP but does not deduct it)"}
              </span>}
        </label>
        <label className="field">
          <span className="field-label">Reason (required, saved in the audit log)</span>
          <textarea className="field-input" rows={2} value={reason} onChange={e => setReason(e.target.value)}
            placeholder="e.g. NCP days as per the client's attendance sheet" />
        </label>
        <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
          If attendance is already approved, saving resets the approvals — get them approved again, then Recompute.
        </div>
        {err && <div className="alert alert-error"><i className="ti ti-alert-circle" /><div>{err}</div></div>}
      </div>
    </Modal>
  );
}

function ImportDaysModal({ cycleId, onClose, onImported }: {
  cycleId: string; onClose: () => void; onImported: (message: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState<"preview" | "save" | "template" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pick(f: File | undefined) {
    setPreview(null); setErr(null);
    if (!f) return;
    const problem = checkImportFile(f);
    if (problem) { setErr(problem); setFile(null); return; }
    setFile(f);
  }

  async function template() {
    setBusy("template");
    const res = await downloadBlobFile(API.payroll.payrollDaysTemplate(cycleId), {}, "Payroll_Days.xlsx");
    if (!res.success) setErr(res.message ?? "Failed to download the template.");
    setBusy(null);
  }

  async function send(dryRun: boolean) {
    if (!file) return;
    setBusy(dryRun ? "preview" : "save"); setErr(null);
    const fd = new FormData();
    fd.append("file", file);
    fd.append("reason", reason.trim());
    if (dryRun) fd.append("dry_run", "true");
    try {
      const { data } = await clientApi.post(API.payroll.payrollDaysImport(cycleId), fd, { headers: { "Content-Type": undefined } });
      if (dryRun) setPreview(data.data);
      else onImported(data.message);
    } catch (e) {
      const d = (e as { response?: { data?: { data?: ImportResult } } })?.response?.data?.data;
      if (d?.rows) setPreview(d);
      setErr(apiMessage(e, dryRun ? "Could not check the file." : "Import failed."));
    } finally {
      setBusy(null);
    }
  }

  const s = preview?.summary;
  const blocked = (s?.error ?? 0) > 0;
  const reasonOk = reason.trim().length >= MIN_REASON;
  return (
    <Modal
      title={<><i className="ti ti-file-import" style={{ marginRight: 8 }} />Import payroll days</>}
      onClose={onClose}
      closeDisabled={!!busy}
      size="lg"
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={!!busy}>Cancel</button>
          {!preview ? (
            <button className="btn btn-filled" onClick={() => send(true)} disabled={!file || !!busy}>
              {busy === "preview" ? "Checking…" : "Preview"}
            </button>
          ) : (
            <button className="btn btn-filled" onClick={() => send(false)}
              disabled={!!busy || blocked || !s?.ready || !reasonOk}
              title={reasonOk ? undefined : `Enter a reason (at least ${MIN_REASON} characters)`}>
              {busy === "save" ? "Saving…" : `Yes, update ${s?.ready ?? 0} employee(s)`}
            </button>
          )}
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 13 }}>
        <div style={{ color: "var(--on-variant)", lineHeight: 1.5 }}>
          Columns: Employee Code, LOP Days (NCP) <em>or</em> Pay Days, Reason. Blank rows are left unchanged. The template
          lists this run&apos;s employees with their eligible and attendance LOP days. Nothing is saved until you confirm,
          and nothing is saved if any row has an error.
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <button className="btn btn-ghost btn-sm" onClick={template} disabled={!!busy}>
            <i className="ti ti-download" /> {busy === "template" ? "Downloading…" : "Download template"}
          </button>
          <label className="btn btn-ghost btn-sm" style={{ cursor: busy ? "default" : "pointer" }}>
            <i className="ti ti-upload" /> {file ? "Choose another file" : "Choose CSV / Excel file"}
            <input ref={inputRef} type="file" accept=".csv,.xlsx" hidden disabled={!!busy}
              onChange={e => pick(e.target.files?.[0])} />
          </label>
          {file && <span><i className="ti ti-file" /> {file.name}</span>}
        </div>
        <label className="field">
          <span className="field-label">Reason for this import (required, saved in the audit log)</span>
          <input className="field-input" value={reason} onChange={e => setReason(e.target.value)}
            placeholder="e.g. NCP days from the client's November attendance sheet" />
        </label>
        {err && <div className="alert alert-error"><i className="ti ti-alert-circle" /><div>{err}</div></div>}
        {s && (
          <div className={`alert ${blocked ? "alert-warn" : "alert-info"}`}>
            <i className="ti ti-list-check" />
            <div>
              Preview (nothing saved yet): {s.ready} to update, {s.no_change} unchanged, {s.error} with errors.
              {blocked && " Fix the rows marked Error and upload the file again — the file is imported all together."}
              {!blocked && s.ready > 0 && " Saving after attendance approval resets the approvals."}
            </div>
          </div>
        )}
        {preview && (
          <div style={{ overflow: "auto", maxHeight: 320, border: "1px solid var(--outline-v)", borderRadius: 8 }}>
            <table className="data-table" style={{ width: "100%", fontSize: 12.5 }}>
              <thead><tr><th>Row</th><th>Employee</th><th>Entered</th><th>Status</th><th>Details</th></tr></thead>
              <tbody>
                {preview.rows.map(r => (
                  <tr key={r.row}>
                    <td>{r.row}</td>
                    <td>{r.name ? `${r.name} (${r.employee_code})` : r.employee_code || "—"}</td>
                    <td>{r.value ? `${r.entered_as === "pay_days" ? "Pay days" : "LOP days"} ${r.value}` : "—"}</td>
                    <td style={{ fontWeight: 600, color: r.status === "error" ? "var(--error)" : r.status === "ready" ? "var(--success)" : "var(--on-variant)" }}>
                      {r.status === "ready" ? "Ready" : r.status === "error" ? "Error" : "No change"}
                    </td>
                    <td style={{ color: r.status === "error" ? "var(--error)" : "var(--on-variant)" }}>{r.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default function PayrollDaysPanel({ cycleId, onChanged }: {
  cycleId: string;
  /** Called after a save / reset / import (approvals may have been reset: refresh the step). */
  onChanged?: () => void;
}) {
  const { data, loading, error, refetch } = useFetch<DaysList>(API.payroll.payrollDays(cycleId));
  const [editing, setEditing] = useState<PayrollDaysRow | null>(null);
  const [importing, setImporting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "override" | "lop" | "attendance_missing">("all");
  const rows = useMemo(() => (data?.results ?? []).filter(r =>
    filter === "override" ? r.override !== null
      : filter === "lop" ? n(r.payroll_lop_days) > 0
        : filter === "attendance_missing" ? r.attendance_available !== "recorded" && r.override === null
          : true), [data, filter]);

  function done(message: string) {
    setEditing(null); setImporting(false); setNotice(message);
    refetch();
    onChanged?.();
  }

  if (loading && !data) {
    return <div style={{ padding: 24, textAlign: "center" }}><i className="ti ti-loader-2 animate-spin" /></div>;
  }
  if (error && !data) {
    return <div className="alert alert-error"><i className="ti ti-alert-circle" /><span>{error}</span></div>;
  }
  const editable = !!data?.editable;
  const overrides = (data?.results ?? []).filter(r => r.override).length;
  const right = { textAlign: "right" as const };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <select className="field-input" style={{ width: 230 }} value={filter} aria-label="Filter payroll days"
          onChange={e => setFilter(e.target.value as typeof filter)}>
          <option value="all">All employees ({data?.results.length ?? 0})</option>
          <option value="override">Entered by HR ({overrides})</option>
          <option value="lop">With LOP days</option>
          <option value="attendance_missing">Attendance missing / partial</option>
        </select>
        {editable && (
          <button className="btn btn-outline btn-sm" style={{ marginLeft: "auto" }} onClick={() => setImporting(true)}>
            <i className="ti ti-file-import" /> Import from Excel
          </button>
        )}
      </div>
      {!editable && data?.lock_reason && (
        <div className="alert alert-info"><i className="ti ti-lock" /><span>{data.lock_reason}</span></div>
      )}
      {notice && <div className="alert alert-success"><i className="ti ti-circle-check" /><span>{notice}</span></div>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Employee</th>
              <th>Basis</th>
              <th style={right}>Salary days</th>
              <th style={right}>Not employed</th>
              <th style={right}>Eligible</th>
              <th style={right}>Attendance LOP</th>
              <th style={right}>Payroll LOP</th>
              <th style={right}>Pay days</th>
              <th>Source</th>
              {editable && <th />}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.employee_uuid}>
                <td>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{r.full_name}</div>
                  <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{r.employee_id}{r.branch ? ` · ${r.branch}` : ""}</div>
                </td>
                <td style={{ fontSize: 12 }}>{SALARY_DAYS_BASIS_LABELS[r.salary_days_basis] ?? r.salary_days_basis}</td>
                <td style={right}>{r.salary_days}</td>
                <td style={right}>{r.not_employed_days}</td>
                <td style={right}>{r.eligible_days}</td>
                <td style={right}>
                  {r.attendance_lop_days}
                  {r.attendance_available !== "recorded" && (
                    <div style={{ fontSize: 11, color: "var(--warning, #b7791f)" }}>
                      {r.attendance_available === "none" ? "No attendance" : "Attendance incomplete"}
                    </div>
                  )}
                </td>
                <td style={{ ...right, fontWeight: 600, color: n(r.payroll_lop_days) > 0 ? "var(--error)" : undefined }}>
                  {r.payroll_lop_days ?? "—"}
                  {!r.lop_deducted && <div style={{ fontSize: 11, color: "var(--outline)" }}>not deducted</div>}
                </td>
                <td style={{ ...right, fontWeight: 600, color: "var(--success)" }}>{r.pay_days ?? "—"}</td>
                <td style={{ fontSize: 12 }}>
                  <span className={r.override ? "badge badge-warning" : undefined}>{SOURCE_LABELS[r.source]}</span>
                  {r.override && (
                    <div style={{ fontSize: 11, color: "var(--on-variant)", maxWidth: 220 }} title={r.override.reason}>
                      {r.override.entered_as === "pay_days" ? "Pay days" : "LOP days"} {r.override.entered_value}
                      {r.override.updated_by ? ` · ${r.override.updated_by}` : ""}
                    </div>
                  )}
                  {r.override_problem && <div style={{ fontSize: 11, color: "var(--error)" }}>{r.override_problem}</div>}
                </td>
                {editable && (
                  <td>
                    <button className="btn btn-ghost btn-sm" onClick={() => setEditing(r)} aria-label={`Edit payroll days of ${r.full_name}`}>
                      <i className="ti ti-edit" />
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && (
          <div style={{ padding: 20, textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>No employees match this filter.</div>
        )}
      </div>
      {editing && <EditDaysModal cycleId={cycleId} row={editing} onClose={() => setEditing(null)} onSaved={done} />}
      {importing && <ImportDaysModal cycleId={cycleId} onClose={() => setImporting(false)} onImported={done} />}
    </div>
  );
}
