"use client";

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import Modal from "@/components/Modal";
import { payrollPeriodsLabel } from "@/types/payroll";

/** An earlier cycle of the branch that is still open (not paid / closed). */
interface OlderOpenCycle {
  cycle_id: string; cycle_reference: string; status: string; cycle_start: string; cycle_end: string;
}

interface BranchPayrollStatus {
  branch_id:   string;
  branch_name: string;
  branch_code: string;
  status:      string | null;
  cycle_id:    string | null;
  /** Readable reference, e.g. HYD-NOV-2026 (the server computes it; cycle_id stays the identifier). */
  cycle_reference?: string | null;
  cycle_start: string | null;
  cycle_end:   string | null;
  paid_at:     string | null;
  older_open_cycles?: OlderOpenCycle[];
}

/** One branch cycle in a multi-branch processing run (preview or result). */
interface BatchRow {
  cycle_id: string; branch: string; cycle_start: string; cycle_end: string; status: string;
  ready: boolean; reason: string; processed?: boolean; payslip_count?: number;
}

/** Cycles that can be put into a multi-branch run (the server re-checks readiness). */
const BATCHABLE = new Set(["attendance_pending", "attendance_approved"]);

interface Props {
  onRunBranch:    (branchId: string, branchName: string) => void;
  onResumeBranch: (cycleId: string, status: string, cycleStart?: string) => void;
  /** The salary month(s) of the branches' current cycles, for the page heading. */
  onPeriods?:     (label: string) => void;
}

const IN_PROGRESS_STATUSES = new Set([
  "draft",
  "attendance_pending",
  "attendance_approved",
  "processing",
  "payslips_generated",
  "query_window_open",
]);

const STATUS_LABEL: Record<string, string> = {
  paid:                "Paid",
  closed:              "Closed",
  cancelled:           "Cancelled",
  draft:               "Draft",
  attendance_pending:  "Awaiting Approval",
  attendance_approved: "Approved",
  processing:          "Processing",
  payslips_generated:  "Payslips Ready",
  query_window_open:   "Query Window",
};

const STATUS_BADGE: Record<string, string> = {
  paid:                "badge badge-success",
  closed:              "badge badge-success",
  cancelled:           "badge badge-error",
  draft:               "badge badge-neutral",
  attendance_pending:  "badge badge-warn",
  attendance_approved: "badge badge-info",
  processing:          "badge badge-info",
  payslips_generated:  "badge badge-primary",
  query_window_open:   "badge badge-info",
};

function fmt(dateStr: string | null) {
  if (!dateStr) return "—";
  return new Date(dateStr).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export default function BranchStatusOverview({ onRunBranch, onResumeBranch, onPeriods }: Props) {
  const { data, loading, error, refetch } =
    useFetch<BranchPayrollStatus[]>(API.payroll.branchStatus);
  useEffect(() => {
    if (data && onPeriods) onPeriods(payrollPeriodsLabel(data.map(b => b.cycle_end)));
  }, [data, onPeriods]);
  const canProcess = usePermission("payroll.edit");
  const [picked, setPicked] = useState<string[]>([]);
  const [batch, setBatch] = useState<{ rows: BatchRow[]; done: boolean } | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);
  const [batchErr, setBatchErr] = useState("");

  async function runBatch(confirm: boolean) {
    setBatchBusy(true); setBatchErr("");
    try {
      const r = await clientApi.post<{ data: { cycles: BatchRow[] } }>(API.payroll.processBatch,
        { cycle_ids: picked, confirm });
      setBatch({ rows: r.data.data.cycles, done: confirm });
      if (confirm) { setPicked([]); refetch(); }
    } catch (e) {
      setBatchErr((e as { response?: { data?: { message?: string } } })?.response?.data?.message ?? "Could not process payroll.");
      if (!confirm) setBatch({ rows: [], done: false });
    } finally {
      setBatchBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="card" style={{ marginBottom: 24 }}>
        <div className="card-header">
          <div className="card-title"><i className="ti ti-building-bank" /> Branch Payroll Status</div>
        </div>
        <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)" }}>
          <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} />
          <div style={{ marginTop: 8, fontSize: 13 }}>Loading branch status…</div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="card" style={{ marginBottom: 24 }}>
        <div className="card-header">
          <div className="card-title"><i className="ti ti-building-bank" /> Branch Payroll Status</div>
        </div>
        <div className="alert alert-error" style={{ margin: 20 }}>
          <i className="ti ti-alert-circle" />
          <span>Failed to load branch status. <button className="btn btn-ghost btn-sm" onClick={refetch}>Retry</button></span>
        </div>
      </div>
    );
  }

  const branches = data ?? [];
  const paidCount      = branches.filter(b => b.status === "paid" || b.status === "closed").length;
  const inProgressCount = branches.filter(b => b.status && IN_PROGRESS_STATUSES.has(b.status)).length;
  const pendingCount   = branches.filter(b => !b.status).length;

  return (
    <div className="card" style={{ marginBottom: 24 }}>
      <div className="card-header">
        <div className="card-title">
          <i className="ti ti-building-bank" /> Branch Payroll Status
        </div>
        <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
          <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
            {branches.length} branch{branches.length !== 1 ? "es" : ""}
          </span>
          {canProcess && picked.length > 0 && (
            <button className="btn btn-filled btn-sm" onClick={() => runBatch(false)} disabled={batchBusy}>
              <i className="ti ti-player-play" /> Process selected ({picked.length})
            </button>
          )}
          <button className="btn btn-ghost btn-sm" onClick={refetch}>
            <i className="ti ti-refresh" /> Refresh
          </button>
        </div>
      </div>

      {batch && (
        <Modal title={batch.done ? "Payroll processing result" : "Process payroll for selected branches"}
          onClose={() => setBatch(null)} maxWidth={560}
          footer={batch.done ? (
            <button className="btn btn-primary" onClick={() => setBatch(null)}>Close</button>
          ) : (<>
            <button className="btn btn-ghost" onClick={() => setBatch(null)}>Cancel</button>
            <button className="btn btn-primary" onClick={() => runBatch(true)}
              disabled={batchBusy || !batch.rows.some(r => r.ready)}>
              {batchBusy ? "Processing…" : `Process ${batch.rows.filter(r => r.ready).length} ready branch(es)`}
            </button>
          </>)}>
          {batchErr && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {batchErr}</div>}
          {!batch.done && batch.rows.some(r => !r.ready) && (
            <div className="alert alert-warn mb-16">
              <i className="ti ti-alert-triangle" />
              <span>Branches that are not ready are left out and keep their current status.</span>
            </div>
          )}
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <tbody>
              {batch.rows.map(r => (
                <tr key={r.cycle_id} style={{ borderBottom: "1px solid var(--outline-v)" }}>
                  <td style={{ padding: "8px 6px", fontWeight: 600 }}>{r.branch}</td>
                  <td style={{ padding: "8px 6px", color: "var(--on-variant)" }}>{fmt(r.cycle_start)} – {fmt(r.cycle_end)}</td>
                  <td style={{ padding: "8px 6px", textAlign: "right" }}>
                    {batch.done
                      ? r.processed
                        ? <span className="badge badge-success">Processed · {r.payslip_count ?? 0} payslips</span>
                        : <span className="badge badge-neutral">Not processed — {r.reason}</span>
                      : r.ready
                        ? <span className="badge badge-success">Ready</span>
                        : <span className="badge badge-warn">{r.reason}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Modal>
      )}

      {/* Summary strip */}
      <div style={{
        display: "grid", gridTemplateColumns: "repeat(3, 1fr)",
        gap: 1, background: "var(--outline-v)",
        borderBottom: "1px solid var(--outline-v)",
      }}>
        {[
          { label: "Paid / Closed",   count: paidCount,       color: "var(--success)", icon: "ti-circle-check" },
          { label: "In Progress",      count: inProgressCount, color: "var(--primary)", icon: "ti-loader-2"     },
          { label: "Not Started",      count: pendingCount,    color: "var(--on-variant)", icon: "ti-clock"     },
        ].map(item => (
          <div key={item.label} style={{
            padding: "14px 20px", background: "var(--bg)",
            display: "flex", alignItems: "center", gap: 12,
          }}>
            <i className={`ti ${item.icon}`} style={{ color: item.color, fontSize: 20 }} />
            <div>
              <div style={{ fontSize: 22, fontWeight: 700, lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>
                {item.count}
              </div>
              <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>{item.label}</div>
            </div>
          </div>
        ))}
      </div>

      {branches.length === 0 ? (
        <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)", fontSize: 14 }}>
          No active branches found. Add branches in Settings → Branch Management.
        </div>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: "var(--bg-low)" }}>
                {[...(canProcess ? [""] : []), "Branch", "Code", "Current Cycle", "Period", "Status", "Action"].map(h => (
                  <th key={h} style={{
                    padding: "10px 16px", textAlign: "left",
                    fontSize: 11, fontWeight: 700, color: "var(--on-variant)",
                    textTransform: "uppercase", letterSpacing: "0.04em",
                    borderBottom: "1px solid var(--outline-v)",
                  }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {branches.map((branch, idx) => {
                const isInProgress = branch.status && IN_PROGRESS_STATUSES.has(branch.status);
                const isPaid = branch.status === "paid" || branch.status === "closed";

                return (
                  <tr key={branch.branch_id} style={{
                    background: idx % 2 === 0 ? "var(--bg)" : "var(--bg-low)",
                    borderBottom: "1px solid var(--outline-v)",
                  }}>
                    {canProcess && (
                      <td style={{ padding: "12px 0 12px 16px", width: 28 }}>
                        {branch.cycle_id && branch.status && BATCHABLE.has(branch.status) && (
                          <input type="checkbox" aria-label={`Select ${branch.branch_name}`}
                            checked={picked.includes(branch.cycle_id)}
                            onChange={e => setPicked(p => e.target.checked
                              ? [...p, branch.cycle_id!] : p.filter(x => x !== branch.cycle_id))} />
                        )}
                      </td>
                    )}
                    <td style={{ padding: "12px 16px", fontWeight: 600, fontSize: 14 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <i className="ti ti-building" style={{ color: "var(--primary)", fontSize: 14 }} />
                        {branch.branch_name}
                      </div>
                    </td>
                    <td style={{ padding: "12px 16px", fontSize: 12, color: "var(--on-variant)", fontVariantNumeric: "tabular-nums" }}>
                      {branch.branch_code || "—"}
                    </td>
                    <td style={{ padding: "12px 16px", fontSize: 13 }}>
                      {branch.cycle_start ? (
                        <span style={{ fontVariantNumeric: "tabular-nums", fontWeight: 600 }}
                          title={branch.cycle_id ? `Cycle ID ${branch.cycle_id}` : undefined}>
                          {branch.cycle_reference || `Cycle #${branch.cycle_id?.slice(-6)}`}
                        </span>
                      ) : (
                        <span style={{ color: "var(--on-variant)", fontSize: 12 }}>No active cycle</span>
                      )}
                      {(branch.older_open_cycles ?? []).map(o => (
                        <div key={o.cycle_id} className="text-xs" style={{ marginTop: 4, color: "var(--warn)" }}>
                          <i className="ti ti-alert-triangle" /> Earlier cycle open:{" "}
                          <button type="button" className="btn-link" title={`Cycle ID ${o.cycle_id}`}
                            style={{ background: "none", border: 0, padding: 0, color: "var(--primary)", fontWeight: 600, cursor: "pointer", textDecoration: "underline" }}
                            onClick={() => onResumeBranch(o.cycle_id, o.status, o.cycle_start)}>
                            {o.cycle_reference}
                          </button>{" "}
                          ({STATUS_LABEL[o.status] ?? o.status})
                        </div>
                      ))}
                    </td>
                    <td style={{ padding: "12px 16px", fontSize: 12, color: "var(--on-variant)", fontVariantNumeric: "tabular-nums" }}>
                      {branch.cycle_start
                        ? `${fmt(branch.cycle_start)} – ${fmt(branch.cycle_end)}`
                        : "—"}
                    </td>
                    <td style={{ padding: "12px 16px" }}>
                      {branch.status ? (
                        <span className={STATUS_BADGE[branch.status] ?? "badge badge-neutral"}>
                          {STATUS_LABEL[branch.status] ?? branch.status}
                        </span>
                      ) : (
                        <span style={{ fontSize: 12, color: "var(--on-variant)" }}>Not started</span>
                      )}
                    </td>
                    <td style={{ padding: "12px 16px" }}>
                      {isPaid ? (
                        <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, color: "var(--success)" }}>
                          <i className="ti ti-circle-check" />
                          {branch.paid_at ? `Paid ${fmt(branch.paid_at)}` : "Paid"}
                        </div>
                      ) : isInProgress && branch.cycle_id && branch.status ? (
                        <button
                          className="btn btn-outline btn-sm"
                          onClick={() => onResumeBranch(branch.cycle_id!, branch.status!, branch.cycle_start ?? undefined)}
                        >
                          <i className="ti ti-player-play" /> Resume
                        </button>
                      ) : (
                        <button
                          className="btn btn-filled btn-sm"
                          onClick={() => onRunBranch(branch.branch_id, branch.branch_name)}
                        >
                          <i className="ti ti-player-play" /> Run Payroll
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
