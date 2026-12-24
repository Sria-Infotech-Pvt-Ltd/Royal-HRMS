"use client";

// Every salary record of an employee, newest first: amounts, the dates it was in force, why and by whom it was recorded, and
// (on request) its earnings, deductions and employer contributions. Replaced records stay listed with their original values.

import { useState } from "react";
import CtcBreakdownPreview from "@/app/dashboard/payroll/_components/CtcBreakdownPreview";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useVisiblePayLines } from "@/hooks/useVisiblePayLines";
import { API } from "@/lib/api/endpoints";
import { formatDate } from "@/lib/formatDate";
import type { EmployeeSalaryConfig } from "@/types/payroll";
import type { CtcPreview } from "@/types/payrollCtc";

const rupees = (amount: string) => `₹${Number(amount).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const muted = { fontSize: 11, color: "var(--on-variant)" };

function RecordBreakdown({ recordId }: { recordId: string }) {
  const breakdown = useFetch<CtcPreview>(API.payroll.employeeSalaryBreakdown(recordId));
  const visibleLineCodes = useVisiblePayLines();
  return <CtcBreakdownPreview preview={breakdown.data} loading={breakdown.loading} error={breakdown.error} visibleLineCodes={visibleLineCodes} />;
}

export default function SalaryHistoryList({ rows }: { rows: EmployeeSalaryConfig[] }) {
  const t = useT();
  const [openId, setOpenId] = useState<string | null>(null);
  const stateLabel = {
    current: t("Current"), scheduled: t("Scheduled"), past: t("Previous"), replaced: t("Replaced"),
  } as const;

  if (rows.length === 0) return <div className="hint">{t("No pay record exists for this employee yet.")}</div>;
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {rows.map(row => {
        const isOpen = openId === row.id;
        const recordedOn = formatDate(row.created_at.slice(0, 10));
        const changedOn = formatDate(row.updated_at.slice(0, 10));
        return (
          <li key={row.id} style={{ borderTop: "1px solid var(--outline-v)", padding: "8px 0", opacity: row.state === "replaced" ? 0.7 : 1 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <div>
                <strong>{rupees(row.annual_ctc)}{t("/year")}</strong> · {rupees(row.monthly_ctc)}{t("/month")}
                <span className={`badge ${row.state === "current" ? "badge-success" : "badge-neutral"}`} style={{ marginLeft: 8 }}>{stateLabel[row.state]}</span>
                {row.is_historical_correction && <span className="badge badge-info" style={{ marginLeft: 6 }}>{t("Historical correction")}</span>}
                <div style={muted}>{[row.structure_name, row.reason_display, row.reason_note].filter(Boolean).join(" · ") || "—"}</div>
                <div style={muted}>
                  {row.created_by_name ? t("Added by {name} on {date}", { name: row.created_by_name, date: recordedOn }) : t("Added on {date}", { date: recordedOn })}
                  {row.modified_by_name && changedOn !== recordedOn && <> · {t("Changed by {name} on {date}", { name: row.modified_by_name, date: changedOn })}</>}
                </div>
              </div>
              <div style={{ textAlign: "right", fontSize: 12 }}>
                {row.effective_to
                  ? t("{start} to {end}", { start: formatDate(row.effective_from), end: formatDate(row.effective_to) })
                  : row.state === "replaced" ? formatDate(row.effective_from) : t("{start} onwards", { start: formatDate(row.effective_from) })}
                <div>
                  <button type="button" className="btn btn-ghost btn-sm" aria-expanded={isOpen} onClick={() => setOpenId(isOpen ? null : row.id)}>
                    {isOpen ? t("Hide details") : t("Show details")}
                  </button>
                </div>
              </div>
            </div>
            {isOpen && <RecordBreakdown recordId={row.id} />}
          </li>
        );
      })}
    </ul>
  );
}
