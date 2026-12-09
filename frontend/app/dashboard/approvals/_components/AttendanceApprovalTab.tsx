"use client";

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { ManagerApproval, PayrollApprovalInfo } from "@/types/payroll";
import AttendanceGatePanel, { type AttendanceGateInfo } from "./AttendanceGatePanel";
import EmployeeAttendanceRow, { type EmployeeRow } from "./EmployeeAttendanceRow";

// ── Types ─────────────────────────────────────────────────────────────────────

interface PendingCycle {
  id: string;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  status: string;
  l1_approver_name: string | null;
  l2_approver_name: string | null;
  attendance_l1_approved_at: string | null;
  attendance_l2_approved_at: string | null;
  payslip_count: number;
}

interface CycleSummary {
  cycle: {
    id: string;
    cycle_start: string;
    cycle_end: string;
    pay_date: string;
    status: string;
    l1_approver: string | null;
    l2_approver: string | null;
    l1_approved_at: string | null;
    l2_approved_at: string | null;
    hr_self_approved_at: string | null;
    manager_approvals: ManagerApproval[];
    mgr_approved_count: number;
    mgr_total_count: number;
    mgr_all_approved: boolean;
    current_user_pending: boolean;
    approval?: PayrollApprovalInfo;
  };
  employees: EmployeeRow[];
  attendance_gaps?: AttendanceGap[];
  attendance_gate?: AttendanceGateInfo;
}

/** Working days without attendance / with incomplete attendance (payroll-eligible employees). */
export interface AttendanceGap {
  employee_uuid: string;
  employee_id: string;
  full_name: string;
  missing_count: number;
  missing_dates: string[];
  incomplete_count: number;
  incomplete_dates: string[];
}

const dayLabel = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "2-digit", month: "short" });

/** Missing / incomplete attendance, employee-wise, to correct before approving
 *  payroll (final approval and processing are blocked until corrected or
 *  overridden). Nothing is marked absent or deducted automatically. */
export function AttendanceGaps({ gaps }: { gaps?: AttendanceGap[] }) {
  const [open, setOpen] = useState(false);
  if (!gaps?.length) return null;
  const missing = gaps.reduce((n, g) => n + g.missing_count, 0);
  const incomplete = gaps.reduce((n, g) => n + g.incomplete_count, 0);
  return (
    <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left", margin: "12px 20px" }}>
      <i className="ti ti-calendar-question" />
      <div style={{ flex: 1 }}>
        <div>
          <strong>Attendance to review</strong> — {gaps.length} employee{gaps.length > 1 ? "s" : ""}: {missing} working
          day{missing === 1 ? "" : "s"} without attendance, {incomplete} incomplete. These are not marked absent and no LOP
          is applied for them; correct them in Attendance (Team Day View → Edit, or Import) before the final approval.
          <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 8 }} onClick={() => setOpen(o => !o)}>
            {open ? "Hide" : "Show"} details
          </button>
        </div>
        {open && (
          <div style={{ overflowX: "auto", marginTop: 8 }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
              <thead>
                <tr>
                  {["Employee", "No attendance", "Incomplete"].map(h => (
                    <th key={h} style={{ textAlign: "left", padding: "6px 8px", borderBottom: "1px solid var(--outline-v)" }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {gaps.map(g => (
                  <tr key={g.employee_uuid}>
                    <td style={{ padding: "6px 8px", whiteSpace: "nowrap" }}>{g.full_name}{g.employee_id ? ` (${g.employee_id})` : ""}</td>
                    <td style={{ padding: "6px 8px" }}>{g.missing_count ? `${g.missing_count}: ${g.missing_dates.map(dayLabel).join(", ")}` : "—"}</td>
                    <td style={{ padding: "6px 8px" }}>{g.incomplete_count ? `${g.incomplete_count}: ${g.incomplete_dates.map(dayLabel).join(", ")}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

interface HistoryCycle {
  id: string;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  status: string;
  status_label: string;
  branch_name: string;
  l1_approver: string | null;
  l1_approved_at: string | null;
  l2_approver: string | null;
  l2_approved_at: string | null;
  my_approved_at: string | null;
}

interface HistoryPage {
  count: number; page: number; page_size: number; total_pages: number; results: HistoryCycle[];
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const fmtDate = (d: string) =>
  new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

const fmtMonth = (d: string) =>
  new Date(d).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

const fmtDateTime = (d: string) =>
  new Date(d).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

// ── Main component ─────────────────────────────────────────────────────────────

export default function AttendanceApprovalTab() {
  const [selectedId,  setSelectedId]  = useState<string | null>(null);
  const [comment,     setComment]     = useState("");
  const [selfApprove, setSelfApprove] = useState(false);
  const [approving,   setApproving]   = useState(false);
  const [apiErr,      setApiErr]      = useState<string | null>(null);
  const [successMsg,  setSuccessMsg]  = useState<string | null>(null);

  const { data: cycles, loading: cyclesLoading, error: cyclesError, refetch: refetchCycles } =
    useFetch<PendingCycle[]>(API.payroll.pendingApprovalCycles);

  const { data: summary, loading: summaryLoading, refetch: refetchSummary } =
    useFetch<CycleSummary>(selectedId ? API.payroll.attendanceSummary(selectedId) : null);

  // A cycle opened from the history list (read-only: it is no longer pending).
  const [openedHistory, setOpenedHistory] = useState<HistoryCycle | null>(null);
  const selected = cycles?.find(c => c.id === selectedId)
    ?? (openedHistory && openedHistory.id === selectedId ? openedHistory : null);

  const l1Done            = !!summary?.cycle.l1_approver;
  const l2Done            = !!summary?.cycle.l2_approver;
  const currentUserPending = summary?.cycle.current_user_pending ?? false;
  const mgrAllApproved    = summary?.cycle.mgr_all_approved ?? false;
  const mgrApprovals      = summary?.cycle.manager_approvals ?? [];
  const mgrApprovedCount  = summary?.cycle.mgr_approved_count ?? 0;
  const mgrTotalCount     = summary?.cycle.mgr_total_count ?? 0;

  // Determine what action the current user can take
  const approvalInfo      = summary?.cycle.approval;
  const configured        = approvalInfo?.mode === "configured";
  const anyOne            = configured && approvalInfo?.l1_condition === "any";
  // Nothing is left to approve once the cycle has left "awaiting approval"
  // (e.g. an L1-only company: L1 completes the approval).
  const stillPending      = summary?.cycle.status === "attendance_pending";
  const l2Needed          = approvalInfo ? approvalInfo.l2_required : true;
  const fullyApproved     = !!summary && !stillPending && l1Done && summary.cycle.status !== "cancelled";
  const canDoL1 = stillPending && currentUserPending && !l1Done;
  // Rule-based cycles: only the configured L2 approver(s); otherwise as before.
  const canDoL2 = stillPending && l2Needed && l1Done && !l2Done
    && (configured ? !!approvalInfo?.current_user_can_l2 : true);
  const approvalLevel: 1 | 2 | null = canDoL1 ? 1 : canDoL2 ? 2 : null;

  async function approve() {
    if (!selectedId || !approvalLevel) return;
    setApproving(true); setApiErr(null);
    try {
      await clientApi.post(API.payroll.approveAttendance(selectedId), {
        level: `L${approvalLevel}`,
        comment,
        self_approve: selfApprove,
      });
      setSuccessMsg(`L${approvalLevel} attendance approval recorded.`);
      setComment("");
      setSelfApprove(false);
      refetchSummary();
      refetchCycles();
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })
        ?.response?.data?.message ?? "Approval failed. Please try again.";
      setApiErr(msg);
    } finally {
      setApproving(false);
    }
  }

  if (cyclesLoading) {
    return (
      <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "60px 20px", justifyContent: "center", fontSize: 13, color: "var(--on-variant)" }}>
        <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 20, color: "var(--primary)" }} />
        Loading pending approval cycles…
      </div>
    );
  }

  if (cyclesError) {
    return <div className="alert alert-error"><i className="ti ti-alert-circle" /> {cyclesError}</div>;
  }

  const nothingPending = !cycles || cycles.length === 0;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>

      {successMsg && <div className="alert alert-success"><i className="ti ti-circle-check" /> {successMsg}</div>}
      {apiErr     && <div className="alert alert-error"><i className="ti ti-alert-circle" /> {apiErr}</div>}

      {nothingPending && (
        <div style={{ padding: "40px 20px", textAlign: "center", color: "var(--on-variant)" }}>
          <i className="ti ti-checks" style={{ fontSize: 40, display: "block", marginBottom: 12, opacity: 0.3 }} />
          <div style={{ fontSize: 14 }}>No payroll cycles pending your attendance approval.</div>
        </div>
      )}

      {/* Cycle selector */}
      {!nothingPending && <div>
        <div style={{ fontSize: 12, fontWeight: 600, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: ".05em", marginBottom: 8 }}>
          Select Payroll Period
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {(cycles ?? []).map(c => (
            <button
              key={c.id}
              onClick={() => { setSelectedId(c.id); setOpenedHistory(null); setApiErr(null); }}
              style={{
                padding: "10px 18px", borderRadius: 10, border: "1.5px solid",
                borderColor: selectedId === c.id ? "var(--primary)" : "var(--outline-v)",
                background: selectedId === c.id ? "rgba(30,78,140,0.07)" : "var(--bg)",
                color: selectedId === c.id ? "var(--primary)" : "var(--on-bg)",
                cursor: "pointer", fontSize: 13, fontWeight: selectedId === c.id ? 700 : 500,
                transition: "all 0.12s",
              }}
            >
              <div>{fmtMonth(c.cycle_start)}</div>
              <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>
                Pay date: {fmtDate(c.pay_date)}
              </div>
            </button>
          ))}
        </div>
      </div>}

      {/* Summary panel */}
      {selectedId && (
        <div className="card">

          {/* Cycle header */}
          <div style={{ padding: "14px 20px", borderBottom: "1px solid var(--outline-v)", display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
            <div>
              <div style={{ fontWeight: 700, fontSize: 15 }}>
                Attendance — {selected ? fmtMonth(selected.cycle_start) : ""}
              </div>
              {selected && (
                <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 2 }}>
                  {fmtDate(selected.cycle_start)} → {fmtDate(selected.cycle_end)}  ·  Pay date {fmtDate(selected.pay_date)}
                </div>
              )}
            </div>

            {/* Approval status pills */}
            {!summaryLoading && summary && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {/* L1: per-manager count */}
                <span style={{
                  padding: "4px 12px", borderRadius: 20, fontSize: 11, fontWeight: 600,
                  background: l1Done ? "rgba(34,197,94,0.12)" : mgrApprovedCount > 0 ? "rgba(234,179,8,0.12)" : "rgba(100,116,139,0.10)",
                  color: l1Done ? "#15803d" : mgrApprovedCount > 0 ? "#92400e" : "var(--on-variant)",
                }}>
                  {mgrTotalCount > 0
                    ? l1Done
                      ? anyOne ? "L1 ✓ Approved" : `L1 ✓ All approvers (${mgrTotalCount})`
                      : anyOne ? `L1 any one of ${mgrTotalCount}` : `L1 ${mgrApprovedCount}/${mgrTotalCount} approvers`
                    : l1Done
                      ? "L1 ✓ Approved"
                      : "L1 Pending"
                  }
                </span>
                {/* L2 (not shown when the company uses L1 only) */}
                {(l2Needed || l2Done) && <span style={{
                  padding: "4px 12px", borderRadius: 20, fontSize: 11, fontWeight: 600,
                  background: l2Done ? "rgba(34,197,94,0.12)" : "rgba(100,116,139,0.10)",
                  color: l2Done ? "#15803d" : "var(--on-variant)",
                }}>
                  {l2Done ? `L2 ✓ ${summary.cycle.l2_approver}`
                    : approvalInfo?.l2_blocked ? "L2 blocked — no approver"
                    : configured && approvalInfo?.l2_approvers.length
                      ? `L2 Waiting · ${approvalInfo.l2_approvers.map(a => a.name).join(", ")}`
                      : "L2 Waiting"}
                </span>}
                {summary.cycle.hr_self_approved_at && (
                  <span style={{
                    padding: "4px 12px", borderRadius: 20, fontSize: 11, fontWeight: 700,
                    background: "rgba(217,119,6,0.12)", color: "#b45309",
                  }}>
                    HR Self-Approved
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Stages nobody can approve until an administrator reassigns them */}
          {!summaryLoading && approvalInfo && (approvalInfo.l1_blocked.length > 0 || approvalInfo.l2_blocked) && (
            <div className="alert alert-warn" style={{ margin: "12px 20px 0" }}>
              <i className="ti ti-alert-triangle" />
              <span>
                {approvalInfo.l1_blocked.length > 0 && `${approvalInfo.l1_blocked.length} L1 approval group(s) have no active approver. `}
                {approvalInfo.l2_blocked && "No active L2 approver. "}
                An administrator must reassign the approver from the payroll run&apos;s approval step.
              </span>
            </div>
          )}

          {/* Per-manager approval breakdown — shown when there are manager rows */}
          {!summaryLoading && mgrTotalCount > 0 && (
            <div style={{ padding: "12px 20px", borderBottom: "1px solid var(--outline-v)", display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: 4 }}>
                {anyOne ? "L1 Sign-off (any one approver)" : "Manager Sign-offs"} ({mgrApprovedCount}/{mgrTotalCount} approved)
              </div>
              {/* Progress bar */}
              <div style={{ height: 4, borderRadius: 99, background: "var(--bg-high)", overflow: "hidden", marginBottom: 4 }}>
                <div style={{
                  height: "100%", borderRadius: 99,
                  width: mgrTotalCount > 0 ? `${(mgrApprovedCount / mgrTotalCount) * 100}%` : "0%",
                  background: mgrAllApproved ? "var(--success)" : "var(--primary)",
                  transition: "width 0.4s ease",
                }} />
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {mgrApprovals.map(row => (
                  <div
                    key={row.id}
                    style={{
                      display: "flex", alignItems: "center", gap: 7,
                      padding: "5px 12px", borderRadius: 20,
                      border: `1.5px solid ${row.approved_at ? "var(--success)" : "var(--outline-v)"}`,
                      background: row.approved_at ? "rgba(34,197,94,0.07)" : "var(--bg-low)",
                      fontSize: 12,
                    }}
                  >
                    <i
                      className={`ti ${row.approved_at ? "ti-circle-check" : "ti-clock"}`}
                      style={{ color: row.approved_at ? "var(--success)" : "var(--on-variant)", fontSize: 13 }}
                    />
                    <span style={{ fontWeight: 600 }}>{row.manager_name ?? "Unassigned"}</span>
                    {row.approved_at && (
                      <span style={{ color: "var(--on-variant)", fontSize: 11 }}>
                        {fmtDateTime(row.approved_at)}
                      </span>
                    )}
                    {row.self_approved_at && (
                      <span style={{
                        padding: "2px 8px", borderRadius: 20, fontSize: 10, fontWeight: 700,
                        background: "rgba(217,119,6,0.12)", color: "#b45309",
                      }}>
                        Self-Approved
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {!summaryLoading && <AttendanceGaps gaps={summary?.attendance_gaps} />}
          {!summaryLoading && selectedId && (
            <AttendanceGatePanel cycleId={selectedId} gate={summary?.attendance_gate} cycleStatus={summary?.cycle.status}
              onChanged={() => { refetchSummary(); refetchCycles(); }} />
          )}

          {/* Attendance table */}
          {summaryLoading ? (
            <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "40px 20px", justifyContent: "center", fontSize: 13, color: "var(--on-variant)" }}>
              <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 18, color: "var(--primary)" }} /> Loading attendance data…
            </div>
          ) : !summary || summary.employees.length === 0 ? (
            <div style={{ padding: "40px 20px", textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>
              No attendance records found for this period.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "2px solid var(--outline-v)" }}>
                    {["Employee", "Department", "Present", "Late", "Half Day", "On Leave", "Absent", "LOP Days", "Hrs Worked"].map(h => (
                      <th key={h} style={{ padding: "10px 12px", textAlign: h === "Employee" || h === "Department" ? "left" : "center", color: "var(--on-variant)", fontWeight: 600, whiteSpace: "nowrap", fontSize: 12 }}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {summary.employees.map(emp => (
                    <EmployeeAttendanceRow
                      key={emp.employee_id}
                      emp={emp}
                      cycleId={selectedId}
                      cycleStart={summary.cycle.cycle_start}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Approval footer */}
          {approvalLevel && !summaryLoading && (
            <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", background: "var(--bg)", display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>
                <i className="ti ti-user-check" style={{ marginRight: 6, color: "var(--primary)" }} />
                {approvalLevel === 1
                  ? "Your sign-off is required — review your team's attendance and approve"
                  : "L2 — Final sign-off on attendance"}
              </div>
              <textarea
                className="field-input"
                rows={2}
                placeholder="Add approval note (optional)…"
                value={comment}
                onChange={e => setComment(e.target.value)}
                style={{ resize: "vertical" }}
              />
              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "var(--on-variant)", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={selfApprove}
                  onChange={e => setSelfApprove(e.target.checked)}
                />
                I also confirm my own attendance for this period is accurate (self-attested)
              </label>
              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                <button
                  className="btn btn-filled"
                  onClick={approve}
                  disabled={approving || summaryLoading}
                >
                  {approving
                    ? <><i className="ti ti-loader-2 animate-spin" /> Approving…</>
                    : <><i className="ti ti-check" /> Approve L{approvalLevel} Attendance</>
                  }
                </button>
              </div>
            </div>
          )}

          {/* Waiting for other managers */}
          {!approvalLevel && !currentUserPending && !l1Done && !summaryLoading && summary && (
            <div style={{ padding: "14px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: "var(--on-variant)" }}>
              <i className="ti ti-clock" />
              {anyOne
                ? "Waiting for one of the L1 approvers to sign off."
                : `Waiting for ${mgrTotalCount - mgrApprovedCount} L1 approver(s) to sign off.`}
            </div>
          )}

          {/* Fully approved */}
          {!approvalLevel && fullyApproved && !summaryLoading && summary && (
            <div style={{ padding: "14px 20px", borderTop: "1px solid var(--outline-v)", background: "rgba(34,197,94,0.06)", display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: "#15803d", fontWeight: 600 }}>
              <i className="ti ti-circle-check" style={{ fontSize: 16 }} />
              {l2Done ? "Attendance fully approved — L1 and L2 sign-off complete."
                : "Attendance approved — payroll can now be processed."}
            </div>
          )}

        </div>
      )}

      <ApprovalHistory
        selectedId={selectedId}
        onOpen={c => { setOpenedHistory(c); setSelectedId(c.id); setApiErr(null); }}
      />
    </div>
  );
}

const fmtStamp = (d: string | null) =>
  d ? new Date(d).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";

/** Past attendance approvals, newest first, paginated on the server. */
function ApprovalHistory({ selectedId, onOpen }: { selectedId: string | null; onOpen: (c: HistoryCycle) => void }) {
  const [page, setPage] = useState(1);
  const { data, loading, error } = useFetch<HistoryPage>(`${API.payroll.approvalHistory}?page=${page}&page_size=10`);
  const rows = data?.results ?? [];
  return (
    <div className="card">
      <div style={{ padding: "14px 20px", borderBottom: "1px solid var(--outline-v)", fontWeight: 700, fontSize: 15 }}>
        <i className="ti ti-history" style={{ marginRight: 6 }} /> Approval History
        {data && <span style={{ fontWeight: 400, fontSize: 12, color: "var(--on-variant)", marginLeft: 8 }}>{data.count} cycle(s)</span>}
      </div>
      {loading ? (
        <div style={{ padding: 24, fontSize: 13, color: "var(--on-variant)" }}>Loading history…</div>
      ) : error ? (
        <div className="alert alert-error" style={{ margin: 16 }}>{error}</div>
      ) : !rows.length ? (
        <div style={{ padding: 24, fontSize: 13, color: "var(--on-variant)" }}>No past attendance approvals yet.</div>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: "2px solid var(--outline-v)", textAlign: "left", color: "var(--on-variant)" }}>
                {["Period", "Branch", "Status", "L1 approved", "L2 approved", "Your sign-off", ""].map(h => (
                  <th key={h} style={{ padding: "10px 12px", fontSize: 12, fontWeight: 600, whiteSpace: "nowrap" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr key={r.id} style={{ borderBottom: "1px solid var(--outline-v)", background: selectedId === r.id ? "rgba(30,78,140,0.05)" : undefined }}>
                  <td style={{ padding: "10px 12px", whiteSpace: "nowrap" }}>
                    <div style={{ fontWeight: 600 }}>{fmtDate(r.cycle_start)} – {fmtDate(r.cycle_end)}</div>
                    <div style={{ fontSize: 11, color: "var(--on-variant)" }}>Pay date {fmtDate(r.pay_date)}</div>
                  </td>
                  <td style={{ padding: "10px 12px" }}>{r.branch_name}</td>
                  <td style={{ padding: "10px 12px" }}>
                    <span className={r.status === "cancelled" ? "badge badge-error" : "badge badge-success"}>{r.status_label}</span>
                  </td>
                  <td style={{ padding: "10px 12px" }}>
                    {r.l1_approver ?? "—"}
                    <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{r.l1_approved_at ? fmtStamp(r.l1_approved_at) : ""}</div>
                  </td>
                  <td style={{ padding: "10px 12px" }}>
                    {r.l2_approver ?? "—"}
                    <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{r.l2_approved_at ? fmtStamp(r.l2_approved_at) : ""}</div>
                  </td>
                  <td style={{ padding: "10px 12px", whiteSpace: "nowrap" }}>{fmtStamp(r.my_approved_at)}</td>
                  <td style={{ padding: "10px 12px", textAlign: "right" }}>
                    <button className="btn btn-ghost btn-sm" onClick={() => onOpen(r)}><i className="ti ti-eye" /> View</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.total_pages > 1 && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "10px 16px", borderTop: "1px solid var(--outline-v)" }}>
          <span style={{ fontSize: 12, color: "var(--on-variant)" }}>Page {data.page} of {data.total_pages}</span>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(p => Math.max(p - 1, 1))}>
              <i className="ti ti-chevron-left" /> Prev
            </button>
            <button className="btn btn-ghost btn-sm" disabled={page >= data.total_pages}
              onClick={() => setPage(p => Math.min(p + 1, data.total_pages))}>
              Next <i className="ti ti-chevron-right" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
