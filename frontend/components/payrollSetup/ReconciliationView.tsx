"use client";

// The three-way check for one entry: register net pay, the journal's Payroll Payable and the bank file. A mismatch shows both sides.

import { useT } from "@/hooks/useI18n";
import type { Reconciliation } from "@/types/payrollAccounting";
import styles from "./setup.module.css";

const STATUS = { ok: { tone: "ok", label: "OK" }, mismatch: { tone: "crit", label: "MISMATCH" }, not_available: { tone: "", label: "Not posted yet" } } as const;

interface ReconciliationViewProps { report: Reconciliation }

export default function ReconciliationView({ report }: ReconciliationViewProps) {
  const t = useT();
  const gone = report.left_out_of_bank_file;
  return (
    <div style={{ marginTop: 12 }}>
      <div className="sechead">{t("RECONCILIATION")}</div>
      <p className={report.all_ok ? "hint" : "hint bad"} role="status">{report.all_ok ? t("Everything agrees.") : t("Something does not agree. See the lines marked MISMATCH.")}</p>
      <table className={styles.table}>
        <thead><tr><th>{t("Check")}</th><th>{t("One side")}</th><th>{t("Other side")}</th><th>{t("Difference")}</th><th>{t("Result")}</th></tr></thead>
        <tbody>{report.checks.map(check => (
          <tr key={check.name}>
            <td>{check.name}</td>
            <td>{check.left_label}: {check.left ?? "—"}</td><td>{check.right_label}: {check.right ?? "—"}</td><td>{check.difference ?? "—"}</td>
            <td><span className={`chip ${STATUS[check.status].tone}`}>{t(STATUS[check.status].label)}</span></td>
          </tr>
        ))}</tbody>
      </table>
      <p className={styles.muted}>
        {t("Left out of the bank file")}: {gone.withheld} {t("withheld")} · {gone.no_net_pay} {t("with no net pay")} · {gone.no_bank_details} {t("with no bank details")}
      </p>
    </div>
  );
}
