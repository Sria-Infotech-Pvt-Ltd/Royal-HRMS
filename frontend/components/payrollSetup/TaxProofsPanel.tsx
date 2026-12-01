"use client";

// Exemption proofs sent in by employees: HR approves (the full amount or a lower one) or rejects with a reason. Once the proof cut-off
// has passed, the tax projection counts only approved proofs. Needs the tax declarations review permission.

import { useState } from "react";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { TaxProof } from "@/types/payrollSetup";
import styles from "./setup.module.css";

const TONE: Record<TaxProof["status"], string> = { pending: "warn", approved: "ok", rejected: "crit" };

export default function TaxProofsPanel() {
  const t = useT();
  const canReview = usePermission("tax_declarations.approve");
  const [status, setStatus] = useState("pending");
  const { rows, loading, error, refetch } = useSetupList<TaxProof>(API.payroll.setup.taxProofs, status ? { status } : {});
  const { send, isSending } = useSetupSend();
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [remarks, setRemarks] = useState<Record<string, string>>({});
  const [problems, setProblems] = useState<string[]>([]);

  async function review(proof: TaxProof, approve: boolean) {
    const body = approve ? { approved_amount: amounts[proof.id] || proof.declared_amount, remarks: remarks[proof.id] ?? "" } : { remarks: remarks[proof.id] ?? "" };
    const result = await send<TaxProof>("post", approve ? API.payroll.setup.taxProofApprove(proof.id) : API.payroll.setup.taxProofReject(proof.id), body);
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
    refetch();
  }

  if (error) return <div className={styles.empty}>{t("You need the tax declarations review permission to see proofs.")}</div>;
  return (
    <div>
      <div className={styles.toolbar}>
        <select className="finput" style={{ width: 170, height: 38 }} value={status} onChange={event => setStatus(event.target.value)} aria-label={t("Status")}>
          <option value="">{t("All statuses")}</option>
          <option value="pending">{t("Pending")}</option>
          <option value="approved">{t("Approved")}</option>
          <option value="rejected">{t("Rejected")}</option>
        </select>
      </div>
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? <div className={styles.empty}>{t("No proofs to show.")}</div> : (
          <table className={styles.table}>
            <thead><tr><th>{t("Employee")}</th><th>{t("Section")}</th><th>{t("Declared")}</th><th>{t("Approved")}</th><th>{t("Status")}</th><th /></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.id}>
                <td>{row.employee_name} <span className={styles.muted}>{row.employee_code}</span></td>
                <td>{row.section_code}</td><td>{row.declared_amount}</td><td>{row.approved_amount ?? "—"}</td>
                <td><span className={`chip ${TONE[row.status]}`}>{t(row.status === "pending" ? "Pending" : row.status === "approved" ? "Approved" : "Rejected")}</span></td>
                <td>
                  {canReview && row.status === "pending" && (
                    <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <input className="finput" style={{ width: 110, height: 34 }} inputMode="decimal" placeholder={row.declared_amount} aria-label={t("Approved amount")} value={amounts[row.id] ?? ""} onChange={event => setAmounts({ ...amounts, [row.id]: event.target.value })} />
                      <input className="finput" style={{ width: 150, height: 34 }} placeholder={t("Remarks")} aria-label={t("Remarks")} value={remarks[row.id] ?? ""} onChange={event => setRemarks({ ...remarks, [row.id]: event.target.value })} />
                      <button className="btn btn-filled btn-sm" type="button" disabled={isSending} onClick={() => review(row, true)}>{t("Approve")}</button>
                      <button className="btn btn-ghost btn-sm" type="button" disabled={isSending} onClick={() => review(row, false)}>{t("Reject")}</button>
                    </span>
                  )}
                </td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
