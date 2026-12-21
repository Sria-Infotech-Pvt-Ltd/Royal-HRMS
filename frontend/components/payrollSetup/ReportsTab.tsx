"use client";

// Payroll reports over the new engine's shadow slips: register, component summary, bank remittance, tax deduction summary and attendance against
// payment days. Filter by period, branch, department and designation; export to CSV or Excel. Needs payroll.view.

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import { useFetch } from "@/hooks/useFetch";
import { useSetupDownload } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { ReportData } from "@/types/payrollAccounting";
import styles from "./setup.module.css";

type ReportKey = "register" | "components" | "bank" | "tax" | "attendance";

const NO_FILTERS = { period_start: "", period_end: "", branch: "", department: "", designation: "" };

export default function ReportsTab() {
  const t = useT();
  const [key, setKey] = useState<ReportKey>("register");
  // Each name is passed straight to the translate function (not looked up through a variable) so the language check can see it.
  const reports: { key: ReportKey; label: string }[] = [
    { key: "register", label: t("Payroll Register") },
    { key: "components", label: t("Salary Component Summary") },
    { key: "bank", label: t("Bank Remittance") },
    { key: "tax", label: t("Tax Deduction Summary") },
    { key: "attendance", label: t("Attendance vs Payment Days") },
  ];
  const [filters, setFilters] = useState(NO_FILTERS);
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString();
  const { data, loading, error } = useFetch<ReportData>(`${API.payroll.setup.report(key)}${query ? `?${query}` : ""}`);
  const { download } = useSetupDownload();
  const [message, setMessage] = useState("");
  const text = (name: keyof typeof NO_FILTERS, label: string) => (
    <input className="finput" style={{ width: 140, height: 38 }} value={filters[name]} placeholder={label} aria-label={label} onChange={event => setFilters({ ...filters, [name]: event.target.value })} />
  );
  const date = (name: "period_start" | "period_end", label: string) => (
    <DateInput className="finput" style={{ width: 160, height: 38 }} value={filters[name]} ariaLabel={label} onChange={iso => setFilters({ ...filters, [name]: iso })} />
  );

  return (
    <div>
      <div className="seg" role="group" aria-label={t("Reports")} style={{ flexWrap: "wrap", marginBottom: 12 }}>
        {reports.map(item => <button key={item.key} type="button" aria-pressed={key === item.key} onClick={() => setKey(item.key)}>{item.label}</button>)}
      </div>
      <div className={styles.toolbar}>
        {date("period_start", t("Period from"))}{date("period_end", t("Period to"))}
        {text("branch", t("Branch"))}{text("department", t("Department"))}{text("designation", t("Designation"))}
        <button className="btn btn-ghost" type="button" onClick={() => setFilters(NO_FILTERS)}>{t("Clear filters")}</button>
        <span className={styles.grow} />
        <button className="btn btn-ghost" type="button" onClick={async () => setMessage(await download(API.payroll.setup.report(key), `${key}.csv`, { ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value)), export: "csv" }))}><i className="ti ti-file-spreadsheet" /> {t("Export CSV")}</button>
        <button className="btn btn-ghost" type="button" onClick={async () => setMessage(await download(API.payroll.setup.report(key), `${key}.xlsx`, { ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value)), export: "xlsx" }))}><i className="ti ti-file-spreadsheet" /> {t("Export Excel")}</button>
      </div>
      {message && <p className="hint" role="alert">{message}</p>}
      {error && <p className="hint bad" role="alert">{error}</p>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : !data || data.rows.length === 0 ? <div className={styles.empty}>{t("No slips match these filters.")}</div> : (
          <table className={styles.table} aria-label={data.title}>
            <thead><tr>{data.columns.map(column => <th key={column.key}>{column.label}</th>)}</tr></thead>
            <tbody>
              {data.rows.map((row, index) => <tr key={index}>{data.columns.map(column => <td key={column.key}>{row[column.key] ?? ""}</td>)}</tr>)}
              {Object.keys(data.totals).length > 0 && (
                <tr style={{ fontWeight: 700 }}><td>{t("Totals")}</td>{data.columns.slice(1).map(column => <td key={column.key}>{data.totals[column.key] ?? ""}</td>)}</tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
