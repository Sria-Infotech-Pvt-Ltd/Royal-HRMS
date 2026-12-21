"use client";

// Payroll periods: the span income tax is projected over (usually a financial year), split into pay sub-periods by
// frequency. Create one with a quick form; each row shows how many sub-periods it has and lists them on demand.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import DateInput from "@/components/shared/DateInput";
import FieldError from "@/components/shared/FieldError";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { PayrollPeriod } from "@/types/payrollSetup";
import { FREQUENCY_LABELS } from "./StructuresTab";
import styles from "./setup.module.css";

interface PeriodsTabProps { canEdit: boolean }

export default function PeriodsTab({ canEdit }: PeriodsTabProps) {
  const t = useT();
  const { rows, loading, refetch } = useSetupList<PayrollPeriod>(API.payroll.setup.periods);
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState({ name: "", start_date: "", end_date: "", frequency: "monthly" });
  const [error, setError] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);

  async function create() {
    const result = await send<PayrollPeriod>("post", API.payroll.setup.periods, form);
    if (!result.ok) { setError(Object.values(result.fieldErrors)[0] || result.message); return; }
    setForm({ name: "", start_date: "", end_date: "", frequency: "monthly" });
    setError("");
    refetch();
  }

  return (
    <div>
      {canEdit && (
        <div className={styles.toolbar}>
          <input className={`finput ${styles.search}`} value={form.name} placeholder={t("Name, e.g. FY 2026-27")} aria-label={t("Name")}
            onChange={event => setForm({ ...form, name: event.target.value })} />
          <DateInput className="finput" style={{ width: 170, height: 38 }} value={form.start_date} ariaLabel={t("Start date")}
            onChange={iso => setForm({ ...form, start_date: iso })} />
          <DateInput className="finput" style={{ width: 170, height: 38 }} value={form.end_date} ariaLabel={t("End date")}
            onChange={iso => setForm({ ...form, end_date: iso })} />
          <button className="btn btn-filled" type="button" onClick={create} disabled={isSending || !form.name || !form.start_date || !form.end_date}>
            <i className="ti ti-plus" /> {t("Add period")}
          </button>
          <FieldError message={error} />
        </div>
      )}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? (
          <div className={styles.empty}>{t("No payroll periods yet.")}</div>
        ) : (
          <table className={styles.table}>
            <thead><tr><th>{t("Name")}</th><th>{t("Start date")}</th><th>{t("End date")}</th><th>{t("Frequency")}</th><th>{t("Sub-periods")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setOpenId(openId === row.id ? null : row.id)}>
                  <td>{row.name}</td>
                  <td>{formatDate(row.start_date)}</td>
                  <td>{formatDate(row.end_date)}</td>
                  <td>{t(FREQUENCY_LABELS[row.frequency])}</td>
                  <td>
                    {row.sub_periods.length}
                    {openId === row.id && (
                      <span className={styles.muted} style={{ display: "block", marginTop: 4 }}>
                        {row.sub_periods.map(period => `${period.start} → ${period.end}`).join(" · ")}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
