"use client";

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useCyclePayslips } from "@/hooks/useCyclePayslips";
import TablePager, { usePagedRows } from "@/components/payroll/TablePager";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { PayrollCycle, SalaryTransferStatus } from "@/types/payroll";
import { amountPayable } from "@/lib/payslipLayout";

interface Props {
  cycleId: string;
  onNext: () => void;
  onBack: () => void;
}


const fmt = (n: number | string) =>
  `₹${Number(n).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;

export default function BankTransferStep({ cycleId, onNext, onBack }: Props) {
  const { data: payslipPage, loading, refetch } =
    useCyclePayslips(cycleId);
  const { data: cycle, refetch: refetchCycle } = useFetch<PayrollCycle>(API.payroll.cycle(cycleId));
  const { data: transferStatus, refetch: refetchTransferStatus } =
    useFetch<SalaryTransferStatus>(API.payroll.salaryTransferStatus(cycleId));

  const [marking, setMarking] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmErr, setConfirmErr] = useState<string | null>(null);

  const payslips = payslipPage?.results ?? [];
  const paged = usePagedRows(payslips);
  // Amount transferred: Final Payable (Net Pay on payslips from before it existed) — as the bank file.
  const totalNet = payslips.reduce((s, p) => s + amountPayable(p), 0);
  const isPaid   = cycle?.status === "paid" || cycle?.status === "closed";
  const transferConfirmed = transferStatus?.batch_status === "confirmed";

  async function confirmTransfer() {
    setConfirming(true);
    setConfirmErr(null);
    try {
      await clientApi.post(API.payroll.confirmSalaryTransfer(cycleId));
      refetchTransferStatus();
    } catch (error: unknown) {
      const msg = (error as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? "Failed to confirm salary transfer.";
      setConfirmErr(msg);
    } finally {
      setConfirming(false);
    }
  }

  async function markPaid() {
    setMarking(true);
    setErr(null);
    try {
      await clientApi.post(API.payroll.markPaid(cycleId));
      refetch();
      refetchCycle();
    } catch (error: unknown) {
      const msg = (error as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? "Failed to mark as paid.";
      setErr(msg);
    } finally {
      setMarking(false);
    }
  }

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-circle-check" /> Mark Payroll as Paid</div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className="badge badge-primary">{fmt(totalNet)} total</span>
          {isPaid && <span className="badge badge-success"><i className="ti ti-check" /> Paid</span>}
        </div>
      </div>

      {isPaid && (
        <div className="alert alert-success" style={{ margin: "0", borderRadius: 0 }}>
          <i className="ti ti-circle-check" />
          <span>All salaries marked as paid. Payroll run for this cycle is complete.</span>
        </div>
      )}

      {err && (
        <div className="alert alert-error" style={{ margin: "0", borderRadius: 0 }}>
          <i className="ti ti-alert-circle" />
          <span>{err}</span>
        </div>
      )}

      {/* Salary Transfer — employer sign-off required before Mark as Paid.
          Employee side (payslip acknowledgement) is read-only here; only
          the confirm action (existing POST .../salary-transfer/confirm/)
          is new — no new backend endpoint. */}
      {!isPaid && (
        <div style={{ padding: "16px 20px", borderBottom: "1px solid var(--outline-v)" }}>
          {confirmErr && (
            <div className="alert alert-error" style={{ marginBottom: 12 }}>
              <i className="ti ti-alert-circle" />
              <span>{confirmErr}</span>
            </div>
          )}
          {transferConfirmed ? (
            <div className="alert alert-success" style={{ margin: 0 }}>
              <i className="ti ti-circle-check" />
              <span>
                Salary transfer confirmed{transferStatus?.confirmed_by ? ` by ${transferStatus.confirmed_by}` : ""}
                {transferStatus?.confirmed_at ? ` on ${new Date(transferStatus.confirmed_at).toLocaleDateString("en-IN")}` : ""}.
                {" "}You can now mark this payroll as paid.
              </span>
            </div>
          ) : (
            <div className="alert alert-warn" style={{ margin: 0, display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <i className="ti ti-alert-triangle" />
                <span>
                  Salary transfer not yet confirmed.
                  {transferStatus && !transferStatus.employee_side_ready && transferStatus.reason
                    ? ` ${transferStatus.reason}`
                    : " Confirm the transfer to lock bank details and enable Mark as Paid."}
                </span>
              </div>
              <button
                className="btn btn-filled btn-sm"
                onClick={confirmTransfer}
                disabled={confirming || !transferStatus?.employee_side_ready}
                title={!transferStatus?.employee_side_ready ? transferStatus?.reason || "Not ready" : undefined}
              >
                {confirming
                  ? <><i className="ti ti-loader-2 animate-spin" /> Confirming…</>
                  : <><i className="ti ti-shield-check" /> Confirm Salary Transfer</>}
              </button>
            </div>
          )}
          {!transferConfirmed && (transferStatus?.blocked_payslips?.length ?? 0) > 0 && (
            <div style={{ marginTop: 10, fontSize: 12 }}>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>
                Holding the transfer ({transferStatus!.blocked_payslips!.length}) — the transfer is confirmed for the whole run at once:
              </div>
              <ul style={{ margin: 0, paddingLeft: 18, color: "var(--on-variant)" }}>
                {transferStatus!.blocked_payslips!.map(b => (
                  <li key={b.payslip_id}>
                    {b.employee_name} ({b.employee_code}) —{" "}
                    {b.reason === "open_query"
                      ? <span style={{ color: "var(--error)" }}>unresolved query (resolve it in Payslip Queries)</span>
                      : <>not acknowledged yet{b.query_deadline
                          ? ` (query window closes ${new Date(b.query_deadline).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })})`
                          : ""}</>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Summary */}
      <div style={{ padding: "20px", display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16, borderBottom: "1px solid var(--outline-v)" }}>
        <div className="stat-card">
          <div className="stat-label">Employees</div>
          <div className="stat-value">{payslips.length}</div>
          <div className="stat-sub">In this payroll run</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Total Net Payable</div>
          <div className="stat-value" style={{ color: "var(--success)" }}>{fmt(totalNet)}</div>
          <div className="stat-sub">Gross − all deductions</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Status</div>
          <div className="stat-value" style={{ color: isPaid ? "var(--success)" : "var(--warn)", fontSize: 18 }}>
            {isPaid ? "Paid" : "Pending"}
          </div>
          <div className="stat-sub">{cycle?.pay_date ? `Pay date: ${cycle.pay_date}` : "—"}</div>
        </div>
      </div>

      {/* Payslip list */}
      {loading ? (
        <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)" }}>
          <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} />
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Employee</th>
                <th>Department</th>
                <th>Branch</th>
                <th style={{ textAlign: "right", color: "var(--success)" }}>Net Salary</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {paged.pageRows.map(p => (
                <tr key={p.id}>
                  <td>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <div style={{ width: 30, height: 30, borderRadius: "50%", background: "var(--primary)", color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 700 }}>
                        {p.employee_name.charAt(0)}
                      </div>
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>{p.employee_name}</div>
                        <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{p.employee_id_code}</div>
                      </div>
                    </div>
                  </td>
                  <td style={{ fontSize: 13 }}>{p.department || "—"}</td>
                  <td style={{ fontSize: 13 }}>{p.branch || "—"}</td>
                  <td style={{ textAlign: "right", fontWeight: 700, color: "var(--success)", fontSize: 14 }}>{fmt(amountPayable(p))}</td>
                  <td>
                    <span className={`badge ${p.status === "paid" ? "badge-success" : "badge-info"}`}>
                      {p.status.charAt(0).toUpperCase() + p.status.slice(1)}
                    </span>
                  </td>
                </tr>
              ))}
              {payslips.length > 0 && (
                <tr style={{ background: "var(--bg-low)" }}>
                  <td style={{ fontWeight: 700 }} colSpan={3}>Total Net Payable</td>
                  <td style={{ textAlign: "right", fontWeight: 800, color: "var(--success)", fontSize: 15 }}>{fmt(totalNet)}</td>
                  <td />
                </tr>
              )}
            </tbody>
          </table>
          <TablePager {...paged} />
        </div>
      )}

      <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {!isPaid && (
            <>
              <button
                className="btn btn-success"
                onClick={markPaid}
                disabled={marking || payslips.length === 0 || !transferConfirmed}
                title={!transferConfirmed ? "Confirm the salary transfer above first" : undefined}
              >
                {marking
                  ? <><i className="ti ti-loader-2 animate-spin" /> Marking Paid…</>
                  : <><i className="ti ti-checks" /> Mark All Paid</>}
              </button>
              {!transferConfirmed && payslips.length > 0 && (
                <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
                  Confirm the salary transfer above to enable this.
                </span>
              )}
            </>
          )}
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn btn-ghost" onClick={onBack} disabled={isPaid}>
            <i className="ti ti-arrow-left" /> Back
          </button>
          <button
            className="btn btn-filled"
            onClick={onNext}
            disabled={!isPaid}
            style={{ opacity: isPaid ? 1 : 0.5 }}
          >
            <i className="ti ti-circle-check" /> Finish Payroll Run
          </button>
        </div>
      </div>
    </div>
  );
}
