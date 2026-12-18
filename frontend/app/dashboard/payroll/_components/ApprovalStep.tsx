"use client";

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import Modal from "@/components/Modal";
import PersonPicker from "./PersonPicker";
import PayrollDaysPanel from "./PayrollDaysPanel";
import { AttendanceGaps, type AttendanceGap } from "@/app/dashboard/approvals/_components/AttendanceApprovalTab";
import AttendanceGatePanel, { type AttendanceGateInfo } from "@/app/dashboard/approvals/_components/AttendanceGatePanel";
import type { PayrollCycle, PayrollSettings, ManagerApprovalStatus } from "@/types/payroll";

interface Props {
  cycleId: string;
  settings: PayrollSettings | null;
  onNext: () => void;
  onBack: () => void;
}

function fmt(dateStr: string | null | undefined) {
  if (!dateStr) return null;
  return new Date(dateStr).toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

export default function ApprovalStep({ cycleId, settings, onNext, onBack }: Props) {
  const { data: cycle, loading: cycleLoading, refetch: refetchCycle } =
    useFetch<PayrollCycle>(API.payroll.cycle(cycleId));

  const { data: mgrs, loading: mgrsLoading, refetch: refetchMgrs } =
    useFetch<ManagerApprovalStatus>(API.payroll.managerApprovals(cycleId));
  // Missing / incomplete attendance (payroll-eligible employees) and the gate:
  // final approval and processing are blocked until corrected or overridden.
  const { data: attSummary, refetch: refetchSummary } = useFetch<{
    attendance_gaps?: AttendanceGap[]; attendance_gate?: AttendanceGateInfo;
  }>(API.payroll.attendanceSummary(cycleId));
  const [reassign, setReassign] = useState<{ level: "L1" | "L2"; approvalId?: string; label: string } | null>(null);

  const approvalLevels = settings?.approval_levels ?? "L1";
  const isL1L2         = approvalLevels === "L1_L2";

  const isL1Done   = !!cycle?.attendance_l1_approved_at;
  const isL2Done   = !!cycle?.attendance_l2_approved_at;
  const gateBlocked = !!attSummary?.attendance_gate?.blocked;
  // The backend refuses processing too; the button only mirrors it.
  const isApproved = cycle?.status === "attendance_approved";
  const canContinue = isApproved && !gateBlocked;

  const approvedCount     = mgrs?.approved_count ?? 0;
  const totalCount        = mgrs?.total_count ?? 0;
  const allMgrsApproved   = mgrs?.all_approved ?? false;
  const myRowPending      = mgrs?.current_user_pending ?? false;
  const noManagersSeeded  = totalCount === 0;
  const info              = mgrs?.approval;
  const configured        = info?.mode === "configured";
  const anyOne            = configured && info?.l1_condition === "any";

  function refetchAll() { refetchCycle(); refetchMgrs(); refetchSummary(); }
  const [showDays, setShowDays] = useState(false);

  if (cycleLoading || mgrsLoading) {
    return (
      <div className="card" style={{ padding: "40px", textAlign: "center", color: "var(--on-variant)" }}>
        <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 28 }} />
        <div style={{ marginTop: 8 }}>Loading approval status…</div>
      </div>
    );
  }

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-user-check" /> Attendance Approval Gate</div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {isApproved
            ? <span className="badge badge-success"><i className="ti ti-check" /> Approved</span>
            : <span className="badge badge-warn"><i className="ti ti-clock" /> Pending</span>}
          <span className="badge badge-info">{isL1L2 ? "L1 + L2 required" : "L1 only"}</span>
          <button className="btn btn-ghost btn-sm" onClick={refetchAll} title="Refresh status">
            <i className="ti ti-refresh" />
          </button>
        </div>
      </div>

      <div className="card-body">

        {canContinue && (
          <div className="alert alert-success" style={{ marginBottom: 20 }}>
            <i className="ti ti-circle-check" />
            <span>All approvals complete. You can now proceed to compute payroll.</span>
          </div>
        )}

        <AttendanceGaps gaps={attSummary?.attendance_gaps} />
        <AttendanceGatePanel cycleId={cycleId} gate={attSummary?.attendance_gate} cycleStatus={cycle?.status}
          onChanged={refetchAll} showReminder />

        {/* Payroll Days: LOP / pay days entered by HR (manual or Excel) replace the
            attendance LOP for this run — e.g. when attendance is kept outside HRMS. */}
        <div style={{ marginBottom: 20 }}>
          <button className="btn btn-outline btn-sm" onClick={() => setShowDays(v => !v)} aria-expanded={showDays}>
            <i className="ti ti-calendar-stats" /> {showDays ? "Hide" : "Payroll days"} (LOP / pay days per employee)
          </button>
          {showDays && (
            <div style={{ marginTop: 12 }}>
              <PayrollDaysPanel cycleId={cycleId} onChanged={refetchAll} />
            </div>
          )}
        </div>

        {/* ── L1 section ─────────────────────────────────────────────────── */}
        <div style={{ marginBottom: 24 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <div style={{
                width: 32, height: 32, borderRadius: "50%", flexShrink: 0,
                display: "flex", alignItems: "center", justifyContent: "center",
                background: isL1Done ? "var(--success)" : "var(--warn)",
                color: "#fff", fontSize: 14,
              }}>
                {isL1Done
                  ? <i className="ti ti-check" />
                  : <span style={{ fontWeight: 700 }}>1</span>}
              </div>
              <div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>Manager Approval (L1)</div>
                <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
                  {configured
                    ? anyOne ? "Any one approver can sign off" : "Every approver signs off on their employees"
                    : <>Each manager must sign off on their team&apos;s attendance</>}
                </div>
              </div>
            </div>
            {!noManagersSeeded && (
              <div style={{ fontSize: 13, fontWeight: 600 }}>
                <span style={{ color: isL1Done ? "var(--success)" : approvedCount > 0 ? "var(--warn)" : "var(--on-variant)" }}>
                  {approvedCount}
                </span>
                <span style={{ color: "var(--on-variant)" }}> / {totalCount} approved</span>
              </div>
            )}
          </div>

          {/* Progress bar */}
          {!noManagersSeeded && totalCount > 0 && (
            <div style={{ height: 6, borderRadius: 99, background: "var(--bg-high)", marginBottom: 14, overflow: "hidden" }}>
              <div style={{
                height: "100%", borderRadius: 99,
                width: `${(approvedCount / totalCount) * 100}%`,
                background: isL1Done ? "var(--success)" : "var(--primary)",
                transition: "width 0.4s ease",
              }} />
            </div>
          )}

          {/* Per-manager rows */}
          {noManagersSeeded ? (
            /* No managers with can_manage_team — HR direct approval */
            <div style={{
              border: `1.5px solid ${isL1Done ? "var(--success)" : "var(--warn)"}`,
              borderRadius: "var(--radius)", padding: "14px 16px",
              background: isL1Done ? "transparent" : "rgba(234,179,8,0.06)",
            }}>
              <div style={{ fontSize: 13, color: "var(--on-variant)", marginBottom: 10 }}>
                <i className="ti ti-info-circle" style={{ marginRight: 6 }} />
                No managers with team management rights are configured — HR can approve directly.
              </div>
              {isL1Done ? (
                <div style={{ fontSize: 12, color: "var(--success)" }}>
                  <i className="ti ti-circle-check" style={{ marginRight: 6 }} />
                  Approved by <strong>{cycle?.l1_approver_name}</strong> on {fmt(cycle?.attendance_l1_approved_at)}
                </div>
              ) : (
                <div style={{ fontSize: 13, color: "var(--on-variant)" }}>
                  <i className="ti ti-info-circle" style={{ marginRight: 6 }} />
                  Approval happens on the Team Approvals page, not here — go to{" "}
                  <strong>HR Ops → Approvals → Attendance Approval</strong> to sign off.
                </div>
              )}
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {(mgrs?.approvals ?? []).map(row => {
                const isApprovedRow = !!row.approved_at;
                return (
                  <div
                    key={row.id}
                    style={{
                      display: "flex", alignItems: "flex-start", gap: 12,
                      padding: "10px 14px", borderRadius: "var(--radius)",
                      border: `1.5px solid ${isApprovedRow ? "var(--success)" : "var(--outline-v)"}`,
                      background: isApprovedRow ? "transparent" : "var(--bg-low)",
                    }}
                  >
                    <div style={{
                      width: 28, height: 28, borderRadius: "50%", flexShrink: 0,
                      display: "flex", alignItems: "center", justifyContent: "center",
                      background: isApprovedRow ? "var(--success)" : "var(--bg-high)",
                      color: isApprovedRow ? "#fff" : "var(--on-variant)",
                      fontSize: 13,
                    }}>
                      {isApprovedRow
                        ? <i className="ti ti-check" />
                        : <i className="ti ti-clock" />}
                    </div>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                        <span style={{ fontWeight: 600, fontSize: 13 }}>
                          {row.manager_name ?? "Unassigned"}
                          {row.employee_count != null && (
                            <span style={{ fontWeight: 400, color: "var(--on-variant)" }}> · {row.employee_count} employee(s)</span>
                          )}
                          {row.reassigned_from_name && (
                            <span style={{ fontWeight: 400, color: "var(--on-variant)" }}> · reassigned from {row.reassigned_from_name}</span>
                          )}
                        </span>
                        <span style={{ display: "flex", gap: 6, alignItems: "center" }}>
                          {!isApprovedRow && row.manager_active === false && (
                            <span className="badge badge-error">No active approver</span>
                          )}
                          <span className={isApprovedRow ? "badge badge-success" : "badge badge-neutral"}>
                            {isApprovedRow ? "Approved" : "Pending"}
                          </span>
                          {info?.can_reassign && !isApprovedRow && !isL1Done && (
                            <button className="btn btn-ghost btn-sm"
                              onClick={() => setReassign({ level: "L1", approvalId: row.id, label: row.manager_name ?? "Unassigned" })}>
                              <i className="ti ti-user-share" /> Reassign
                            </button>
                          )}
                        </span>
                      </div>
                      {isApprovedRow && (
                        <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>
                          {fmt(row.approved_at)}
                          {row.note && <span style={{ marginLeft: 8, fontStyle: "italic" }}>&quot;{row.note}&quot;</span>}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}

              {/* Current user's row still pending — direct them to Team Approvals, not here */}
              {myRowPending && !isL1Done && (
                <div style={{
                  padding: "14px 16px", borderRadius: "var(--radius)",
                  border: "1.5px solid var(--primary)", background: "rgba(30,78,140,0.06)",
                  marginTop: 4,
                }}>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>
                    <i className="ti ti-user-check" style={{ marginRight: 6 }} />
                    Your sign-off is required — approve it from{" "}
                    <strong>HR Ops → Approvals → Attendance Approval</strong>.
                  </div>
                </div>
              )}

              {!myRowPending && !isL1Done && !allMgrsApproved && (
                <div className="alert alert-info" style={{ marginTop: 4 }}>
                  <i className="ti ti-info-circle" />
                  <span>Waiting for other managers to approve. Refresh to check latest status.</span>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Connector between L1 and L2 */}
        {isL1L2 && (
          <div style={{ width: 2, height: 20, background: isL1Done ? "var(--success)" : "var(--outline-v)", margin: "0 0 24px 16px" }} />
        )}

        {/* ── L2 section ─────────────────────────────────────────────────── */}
        {isL1L2 && (
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
              <div style={{
                width: 32, height: 32, borderRadius: "50%", flexShrink: 0,
                display: "flex", alignItems: "center", justifyContent: "center",
                background: isL2Done ? "var(--success)" : isL1Done ? "var(--warn)" : "var(--bg-high)",
                color: isL2Done || isL1Done ? "#fff" : "var(--on-variant)", fontSize: 14,
              }}>
                {isL2Done
                  ? <i className="ti ti-check" />
                  : <span style={{ fontWeight: 700 }}>2</span>}
              </div>
              <div>
                <div style={{ fontWeight: 600, fontSize: 14, color: isL1Done ? "var(--on-bg)" : "var(--on-variant)" }}>
                  {configured ? "Final Approval (L2)" : "HR Approval (L2)"}
                </div>
                <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
                  {configured
                    ? `Approver: ${info?.l2_approvers.map(a => a.name).join(", ") || "none available"}`
                    : "HR verifies and signs off — unlocks payroll processing"}
                </div>
              </div>
              {configured && info?.can_reassign && !isL2Done && (
                <button className="btn btn-ghost btn-sm" style={{ marginLeft: "auto" }}
                  onClick={() => setReassign({ level: "L2", label: "L2 approver" })}>
                  <i className="ti ti-user-share" /> Reassign
                </button>
              )}
            </div>
            {configured && info?.l2_blocked && !isL2Done && (
              <div className="alert alert-warn" style={{ marginBottom: 10 }}>
                <i className="ti ti-alert-triangle" />
                <span>No active L2 approver for this cycle — an administrator must reassign it.</span>
              </div>
            )}

            <div style={{
              padding: "14px 16px", borderRadius: "var(--radius)",
              border: `1.5px solid ${isL2Done ? "var(--success)" : isL1Done ? "var(--warn)" : "var(--outline-v)"}`,
              background: !isL1Done ? "var(--bg-low)" : isL1Done && !isL2Done ? "rgba(234,179,8,0.06)" : "transparent",
              opacity: isL1Done ? 1 : 0.6,
            }}>
              {isL2Done ? (
                <div style={{ fontSize: 12, color: "var(--success)" }}>
                  <i className="ti ti-circle-check" style={{ marginRight: 6 }} />
                  Approved by <strong>{cycle?.l2_approver_name}</strong> on {fmt(cycle?.attendance_l2_approved_at)}
                </div>
              ) : !isL1Done ? (
                <div style={{ fontSize: 13, color: "var(--on-variant)" }}>
                  <i className="ti ti-lock" style={{ marginRight: 6 }} />
                  Waiting for all managers (L1) to approve first
                </div>
              ) : (
                <>
                  <div style={{ fontSize: 13, marginBottom: 12 }}>
                    All {totalCount > 0 ? totalCount : ""} manager(s) have approved.
                    HR sign-off is the final step before payroll can be processed.
                  </div>
                  <div className="alert alert-info" style={{ marginTop: 0 }}>
                    <i className="ti ti-info-circle" />
                    <span>
                      Waiting for HR to sign off from{" "}
                      <strong>HR Ops → Approvals → Attendance Approval</strong> — not done here.
                    </span>
                  </div>
                </>
              )}
            </div>
          </div>
        )}

      </div>

      {reassign && (
        <ReassignModal cycleId={cycleId} target={reassign}
          onClose={() => setReassign(null)} onDone={() => { setReassign(null); refetchAll(); }} />
      )}

      <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "space-between", gap: 10 }}>
        <div>
          {cycle && (
            <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
              Cycle: {cycle.cycle_start} → {cycle.cycle_end} · Pay date: {cycle.pay_date}
            </span>
          )}
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> Back</button>
          <button
            className="btn btn-filled"
            onClick={onNext}
            disabled={!canContinue}
            style={{ opacity: canContinue ? 1 : 0.5 }}
          >
            Continue <i className="ti ti-arrow-right" />
          </button>
        </div>
      </div>
    </div>
  );
}

/** Administrator replaces an L1 or L2 approver (audited; it never approves anything). */
function ReassignModal({ cycleId, target, onClose, onDone }: {
  cycleId: string;
  target: { level: "L1" | "L2"; approvalId?: string; label: string };
  onClose: () => void;
  onDone: () => void;
}) {
  const [userId, setUserId] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function save() {
    setBusy(true); setErr("");
    try {
      await clientApi.post(API.payroll.reassignApprover(cycleId), {
        level: target.level, approval_id: target.approvalId, user_id: userId, reason: reason.trim(),
      });
      onDone();
    } catch (e) {
      setErr((e as { response?: { data?: { message?: string } } })?.response?.data?.message ?? "Could not reassign.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={`Reassign ${target.level} approver — ${target.label}`} onClose={onClose} maxWidth={460}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={save} disabled={busy || !userId || !reason.trim()}>
          {busy ? "Saving…" : "Reassign"}
        </button>
      </>}>
      {err && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {err}</div>}
      <PersonPicker purpose="reassign" cycleId={cycleId} label="New approver *" value={userId}
        onChange={id => setUserId(id)} />
      <div className="field-group">
        <label className="field-label">Reason *</label>
        <textarea className="field-input" rows={2} value={reason} onChange={e => setReason(e.target.value)}
          placeholder="e.g. Approver has left the company" />
      </div>
      <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 8 }}>
        The reassignment is recorded in the audit log. The new approver still has to approve.
      </div>
    </Modal>
  );
}
