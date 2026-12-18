"use client";

// Approved separations whose last working day has passed but which were never
// processed (before automatic separation was switched on, or while it is off).
// Read-only list: HR opens a request and uses "Separate Employee" there after
// reviewing it. The backend limits rows to requests this viewer may manage.

import Link from "next/link";
import { useFetch } from "@/hooks/useFetch";
import type { SeparationBacklogRow } from "@/types/separation";
import { fmtDate } from "../_workflow";

export default function SeparationBacklogPanel() {
  const { data, loading, error } = useFetch<SeparationBacklogRow[]>("/separation/backlog/");
  const rows = data ?? [];

  if (loading || (!error && rows.length === 0)) return null;

  return (
    <div className="card mb-16">
      <div className="card-header">
        <span className="card-title">
          <i className="ti ti-user-exclamation" /> Awaiting Separation ({rows.length})
        </span>
      </div>
      {error ? (
        <div className="card-body"><div className="alert alert-error"><i className="ti ti-alert-circle" /> {error}</div></div>
      ) : (
        <>
          <div className="card-body" style={{ fontSize: 12, color: "var(--on-variant)", paddingBottom: 0 }}>
            These employees&apos; last working day has passed but they have not been separated yet. Review each one,
            then open it to separate the employee.
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Request</th><th>Employee</th><th>Branch</th><th>Type</th><th>Last Working Day</th>
                  <th>Account</th><th>Clearance</th><th>Pending Approvals Held</th><th>Final Payroll</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(row => (
                  <tr key={row.request_id}>
                    <td><Link href={`/dashboard/separation/${row.request_id}`}>{row.request_number}</Link></td>
                    <td>{row.employee_name}<div style={{ fontSize: 11, color: "var(--on-variant)" }}>{row.employee_id}</div></td>
                    <td>{row.branch || "—"}</td>
                    <td>{row.separation_type}</td>
                    <td>{fmtDate(row.last_working_day)}</td>
                    <td>{row.account_status}</td>
                    <td>{row.clearance_status}</td>
                    <td>{row.pending_approvals}</td>
                    <td>{row.final_payroll_status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
