"use client";

// Shadow comparison: pick a live payroll cycle, let the new engine make its own (shadow) slips for the same people and
// period, then compare per employee and component. Differences above the tolerance (Settings) are highlighted. Live payroll
// is only read, never changed.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useSetupDownload, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { rowsOf } from "@/lib/listResponse";
import type { PayrollCycle } from "@/types/payroll";
import type { ComparisonReport } from "@/types/payrollSetup";
import styles from "./setup.module.css";

interface ShadowTabProps { canEdit: boolean }

export default function ShadowTab({ canEdit }: ShadowTabProps) {
  const t = useT();
  const { data: cyclePage } = useFetch<{ results: PayrollCycle[] }>(`${API.payroll.cycles}?page_size=50`);
  const cycles = rowsOf<PayrollCycle>(cyclePage);
  const [cycleId, setCycleId] = useState("");
  const [onlyFlagged, setOnlyFlagged] = useState(true);
  const { data: report, loading, refetch } = useFetch<ComparisonReport>(cycleId ? `${API.payroll.setup.shadowCompare}?cycle=${cycleId}` : null);
  const { send, isSending } = useSetupSend();
  const { download } = useSetupDownload();
  const [message, setMessage] = useState("");
  const rows = (report?.rows ?? []).filter(row => !onlyFlagged || row.flagged);

  async function run() {
    const result = await send<{ created: number; errors: string[] }>("post", API.payroll.setup.shadowRun, { cycle: cycleId });
    setMessage(result.ok ? [result.message, ...(result.data?.errors ?? [])].join(" ") : result.message);
    refetch();
  }

  return (
    <div>
      <div className={styles.toolbar}>
        <select className="finput" style={{ width: 300, height: 38 }} value={cycleId} onChange={event => setCycleId(event.target.value)} aria-label={t("Live payroll cycle")}>
          <option value="">{t("Choose a live payroll cycle")}</option>
          {cycles.map(cycle => <option key={cycle.id} value={cycle.id}>{cycle.cycle_start} → {cycle.cycle_end}{cycle.branch_name ? ` · ${cycle.branch_name}` : ""}</option>)}
        </select>
        {canEdit && <button className="btn btn-filled" type="button" disabled={!cycleId || isSending} onClick={run}><i className="ti ti-player-play" /> {isSending ? t("Running…") : t("Run the new engine for this cycle")}</button>}
        <span className={styles.grow} />
        <label className="chkline"><input type="checkbox" checked={onlyFlagged} onChange={event => setOnlyFlagged(event.target.checked)} />{t("Only differences")}</label>
        <button className="btn btn-ghost" type="button" disabled={!cycleId} onClick={async () => setMessage(await download(API.payroll.setup.shadowCompare, "shadow-comparison.csv", { cycle: cycleId, export: "csv" }))}>
          <i className="ti ti-file-spreadsheet" /> {t("CSV")}
        </button>
      </div>
      {message && <p className="hint" style={{ marginBottom: 10 }}>{message}</p>}
      {report && (
        <p className="hint" style={{ marginBottom: 10 }}>
          {t("{compared} employees compared · {flagged} differences above ₹{tolerance} · {missing} without a new slip", {
            compared: report.summary.employees_compared, flagged: report.summary.differences_flagged, tolerance: report.tolerance,
            missing: report.summary.without_new_slip.length,
          })}
        </p>
      )}
      <div className={styles.wrap}>
        {!cycleId ? <div className={styles.empty}>{t("Choose a live payroll cycle to compare.")}</div> : loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{onlyFlagged ? t("No differences above the tolerance.") : t("Nothing to compare yet. Run the new engine for this cycle.")}</div>
        ) : (
          <table className={styles.table}>
            <thead><tr><th>{t("Employee ID")}</th><th>{t("Component")}</th><th>{t("Live payroll")}</th><th>{t("New engine")}</th><th>{t("Difference")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={`${row.employee_code}-${row.component}`} style={row.flagged ? { background: "var(--warn-bg)" } : undefined}>
                  <td className={styles.mono}>{row.employee_code}</td>
                  <td className={styles.mono}>{row.component}</td>
                  <td>{row.live}</td>
                  <td>{row.new}</td>
                  <td style={{ fontWeight: row.flagged ? 700 : 400, color: row.flagged ? "var(--warn)" : undefined }}>{row.difference}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
