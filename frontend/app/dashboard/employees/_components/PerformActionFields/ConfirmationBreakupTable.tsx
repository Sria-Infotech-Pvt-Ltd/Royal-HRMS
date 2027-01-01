"use client";

// The salary breakup of a confirmation, exactly as payroll calculated it. Only each earning's share of the CTC is worked out here, so
// that HR can compare it with the salary structure.

import { useT } from "@/hooks/useI18n";
import { formatRupees } from "@/lib/confirmation";
import type { ConfirmationBreakup } from "@/types/confirmation";
import type { CtcPreviewRow } from "@/types/payrollCtc";

const NUMBER_CELL = { textAlign: "right", padding: "5px 0 5px 12px", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" } as const;

/** 40 or 33.33: an earning's share of the CTC, from the annual amounts. */
const shareOf = (amount: string, total: string) => Number((Number(amount) / Number(total) * 100).toFixed(2));

/** The rule of an earning in the words of Payroll Configuration: "50% of CTC", or "Remaining CTC (30%)" for the one that takes the rest. */
function ruleOf(row: CtcPreviewRow, annualCtc: string, t: ReturnType<typeof useT>): string {
  const percent = shareOf(row.annual, annualCtc);
  return row.calculation_type === "balance_to_ctc" ? `${t("Remaining CTC")} (${percent}%)` : t("{percent}% of CTC", { percent });
}

function Rows({ title, rows, annualCtc }: { title: string; rows: CtcPreviewRow[]; annualCtc?: string }) {
  const t = useT();
  const shown = rows.filter(row => Number(row.monthly) !== 0);
  if (shown.length === 0) return null;
  return (
    <>
      <tr><th colSpan={3} scope="colgroup" style={{ textAlign: "left", padding: "10px 0 4px", fontSize: 11.5, color: "var(--muted)" }}>{title}</th></tr>
      {shown.map(row => (
        <tr key={row.key} style={{ borderTop: "1px solid var(--line)" }}>
          <td style={{ padding: "5px 0" }}>
            {t(row.label)}
            {annualCtc && <span style={{ marginLeft: 8, fontSize: 11.5, color: "var(--muted)" }}>{ruleOf(row, annualCtc, t)}</span>}
          </td>
          <td style={NUMBER_CELL}>{formatRupees(row.monthly)}</td>
          <td style={NUMBER_CELL}>{formatRupees(row.annual)}</td>
        </tr>
      ))}
    </>
  );
}

function Total({ label, monthly, annual }: { label: string; monthly: string; annual: string }) {
  return (
    <tr style={{ borderTop: "1px solid var(--line)", fontWeight: 700 }}>
      <td style={{ padding: "6px 0" }}>{label}</td>
      <td style={NUMBER_CELL}>{formatRupees(monthly)}</td>
      <td style={NUMBER_CELL}>{formatRupees(annual)}</td>
    </tr>
  );
}

export default function ConfirmationBreakupTable({ breakup }: { breakup: ConfirmationBreakup }) {
  const t = useT();
  const { summary } = breakup;
  return (
    <div className="rvcard" style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
        <thead>
          <tr style={{ fontSize: 11.5, color: "var(--muted)" }}>
            <th style={{ textAlign: "left", padding: "5px 0" }}>{t("Component")}</th>
            <th style={NUMBER_CELL}>{t("Monthly")}</th>
            <th style={NUMBER_CELL}>{t("Annual")}</th>
          </tr>
        </thead>
        <tbody>
          <Rows title={t("Earnings")} rows={breakup.earnings} annualCtc={summary.annual_ctc} />
          <Total label={t("Gross pay")} monthly={summary.gross_monthly} annual={summary.gross_annual} />
          <Rows title={t("Employer contributions")} rows={breakup.employer_contributions} />
          <Rows title={t("Deductions")} rows={breakup.employee_deductions} />
          <Total label={summary.net_is_estimated ? t("Take-home pay (estimated)") : t("Take-home pay")} monthly={summary.net_monthly} annual={summary.net_annual} />
        </tbody>
      </table>
    </div>
  );
}
