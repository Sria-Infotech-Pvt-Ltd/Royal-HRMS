"use client";

import { useT } from "@/hooks/useI18n";
import { formatPayAmount as fmt } from "@/lib/formatMoney";
import type { CycleTotals } from "@/types/payrollCtc";

/** Whole-cycle totals summed by the backend over every payslip (the table below shows one page at a time). */
export default function EarningsSummaryCards({ totals }: { totals: CycleTotals | null }) {
  const t = useT();
  if (!totals) return null;
  const count = totals.payslip_count;
  const cards: [string, string, string, string][] = [
    [t("Total Monthly CTC"), totals.monthly_ctc, count === 1 ? t("{count} employee", { count }) : t("{count} employees", { count }), "var(--on-bg)"],
    [t("Gross Pay"), totals.gross_earnings, t("Earnings paid to employees"), "var(--primary)"],
    [t("Employee Deductions"), totals.employee_deductions, t("PF, VPF, ESI, PT, LWF, TDS, recoveries"), "var(--error)"],
    [t("Employer Contributions"), totals.employer_contributions, t("Company cost, not deducted from pay"), "var(--info)"],
    [t("Net Pay"), totals.net_pay, t("Gross − employee deductions + adjustments"), "var(--success)"],
  ];
  return (
    <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))" }}>
      {cards.map(([label, value, sub, color]) => (
        <div key={label} className="stat-card">
          <div className="stat-label">{label}</div>
          <div className="stat-value" style={{ color }}>{fmt(value)}</div>
          <div className="stat-sub">{sub}</div>
        </div>
      ))}
    </div>
  );
}
