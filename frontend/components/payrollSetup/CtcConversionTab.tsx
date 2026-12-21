"use client";

// CTC conversion: turn everyone's current CTC setup into DRAFT assignments on a chosen structure, with a review of the old
// monthly breakdown against the new one. Nothing is submitted here: review the drafts in Assignments and submit those you
// agree with. Employees who already have an assignment made in Payroll setup are skipped.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { ConversionReport, SalaryStructure } from "@/types/payrollSetup";
import styles from "./setup.module.css";

interface CtcConversionTabProps { canEdit: boolean }

export default function CtcConversionTab({ canEdit }: CtcConversionTabProps) {
  const t = useT();
  const { rows: structures } = useSetupList<SalaryStructure>(API.payroll.setup.structures, { status: "published" });
  const { send, isSending } = useSetupSend();
  const [structure, setStructure] = useState("");
  const [report, setReport] = useState<ConversionReport | null>(null);
  const [message, setMessage] = useState("");
  const [openCode, setOpenCode] = useState<string | null>(null);

  async function convert() {
    const result = await send<ConversionReport>("post", API.payroll.setup.ctcConversion, { structure });
    setMessage(result.message);
    if (result.ok) setReport(result.data);
  }

  return (
    <div style={{ display: "grid", gap: 12 }}>
      <div className="note info"><b>{t("Drafts only")}</b>{t("This makes draft assignments for review. Nothing changes in live payroll and nothing is submitted.")}</div>
      {canEdit && (
        <div className={styles.toolbar}>
          <select className="finput" style={{ width: 320, height: 38 }} value={structure} onChange={event => setStructure(event.target.value)} aria-label={t("Salary structure")}>
            <option value="">{t("Choose the structure to convert to")}</option>
            {structures.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
          </select>
          <button className="btn btn-filled" type="button" disabled={!structure || isSending} onClick={convert}>{isSending ? t("Converting…") : t("Make draft assignments")}</button>
        </div>
      )}
      {message && <p className="hint">{message}</p>}
      {report && (
        <div className={styles.wrap}>
          <table className={styles.table}>
            <thead><tr><th>{t("Employee ID")}</th><th>{t("Annual CTC")}</th><th>{t("From date")}</th><th>{t("Base (per month)")}</th><th>{t("Mismatches")}</th></tr></thead>
            <tbody>
              {report.employees.map(entry => (
                <tr key={entry.employee_code} className={styles.clickable} onClick={() => setOpenCode(openCode === entry.employee_code ? null : entry.employee_code)}>
                  <td className={styles.mono}>{entry.employee_code}</td>
                  <td>{entry.annual_ctc}</td>
                  <td>{formatDate(entry.from_date)}</td>
                  <td>{entry.base}</td>
                  <td>
                    {entry.error ? <span className="hint bad">{entry.error}</span> : <span className={`chip ${entry.mismatches ? "warn" : "ok"}`}>{entry.mismatches}</span>}
                    {openCode === entry.employee_code && entry.rows.length > 0 && (
                      <span className={styles.muted} style={{ display: "block", marginTop: 6 }}>
                        {entry.rows.map(row => `${row.component}: ${row.live} → ${row.new}${row.flagged ? " ⚠" : ""}`).join(" · ")}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {report.skipped.length > 0 && <p className="hint" style={{ padding: 12 }}>{t("Skipped:")} {report.skipped.map(item => item.employee_code).join(", ")}</p>}
        </div>
      )}
    </div>
  );
}
