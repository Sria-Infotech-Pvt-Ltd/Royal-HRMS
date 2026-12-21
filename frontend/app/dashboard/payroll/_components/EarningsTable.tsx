"use client";

import { Fragment, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { formatPayAmount as fmt } from "@/lib/formatMoney";
import type { EmployeePayslip } from "@/types/payroll";
import type { CycleTotals } from "@/types/payrollCtc";
import PayslipCalculationDetail from "./PayslipCalculationDetail";

interface Props {
  payslips: EmployeePayslip[];
  totals: CycleTotals | null;
  isAttendanceBased: boolean;
}

const paise = (value: string | number | null | undefined) => Math.round(Number(value ?? 0) * 100);

/** Everything earned beyond Basic and HRA (special allowance, other components, reimbursements, bonus): a display
 *  split of the stored gross, in whole paise so nothing is lost to floating point. */
function otherEarnings(p: EmployeePayslip): number {
  return (paise(p.gross_earnings) - paise(p.basic) - paise(p.hra)) / 100;
}

const COLUMNS = 11;

export default function EarningsTable({ payslips, totals, isAttendanceBased }: Props) {
  const t = useT();
  const [expanded, setExpanded] = useState<string | null>(null);
  const num = { textAlign: "right" as const, fontSize: 13 };

  return (
    <div className="table-wrap">
      <table style={{ fontVariantNumeric: "tabular-nums" }}>
        <thead>
          <tr>
            <th scope="col">{t("Employee")}</th>
            <th scope="col">{t("Company Code")}</th>
            <th scope="col" style={{ textAlign: "right" }}>{t("Monthly CTC")}</th>
            <th scope="col" style={{ textAlign: "right" }}>{t("Basic")}</th>
            <th scope="col" style={{ textAlign: "right" }}>{t("HRA")}</th>
            <th scope="col" style={{ textAlign: "right" }}>{t("Other Earnings")}</th>
            <th scope="col" style={{ textAlign: "right", color: "var(--success)" }}>{t("Gross")}</th>
            <th scope="col" style={{ textAlign: "right", color: "var(--error)" }}>{t("Employee Deductions")}</th>
            <th scope="col" style={{ textAlign: "right", color: "var(--info)" }}>{t("Employer Contributions")}</th>
            <th scope="col" style={{ textAlign: "right", color: "var(--success)" }}>{t("Net Pay")}</th>
            <th scope="col"><span className="sr-only">{t("Details")}</span></th>
          </tr>
        </thead>
        <tbody>
          {payslips.map(p => {
            const isOpen = expanded === p.id;
            return (
              <Fragment key={p.id}>
                <tr>
                  <td>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{p.employee_name}</div>
                    <div style={{ fontSize: 11, color: "var(--on-variant)" }}>
                      {p.employee_id_code}
                      {p.is_outdated && (
                        <span className="badge badge-warn" style={{ marginLeft: 6 }} title={p.outdated_reason}>{t("Outdated")}</span>
                      )}
                    </div>
                  </td>
                  <td style={{ fontSize: 12 }}>{p.branch || "—"}</td>
                  <td style={num}>{fmt(p.monthly_ctc)}</td>
                  <td style={num}>{fmt(p.basic)}</td>
                  <td style={num}>{fmt(p.hra)}</td>
                  <td style={num}>{fmt(otherEarnings(p))}</td>
                  <td style={{ ...num, fontWeight: 700, color: "var(--success)" }}>{fmt(p.gross_earnings)}</td>
                  <td style={{ ...num, fontWeight: 600, color: "var(--error)" }}>{fmt(p.total_deductions)}</td>
                  <td style={{ ...num, color: "var(--info)" }}>{p.calculation_version ? fmt(p.employer_contributions_total) : "—"}</td>
                  <td style={{ ...num, fontWeight: 700, color: "var(--success)" }}>{fmt(p.net_pay)}</td>
                  <td>
                    <button type="button" className="btn btn-ghost btn-sm" aria-expanded={isOpen}
                      aria-label={isOpen ? t("Hide details for {name}", { name: p.employee_name }) : t("Show details for {name}", { name: p.employee_name })}
                      onClick={() => setExpanded(isOpen ? null : p.id)}>
                      <i className={`ti ${isOpen ? "ti-chevron-up" : "ti-chevron-down"}`} aria-hidden />
                    </button>
                  </td>
                </tr>
                {isOpen && (
                  <tr style={{ background: "var(--bg-low)" }}>
                    <td colSpan={COLUMNS} style={{ padding: 0 }}>
                      <PayslipCalculationDetail payslip={p} isAttendanceBased={isAttendanceBased} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
          {totals && payslips.length > 0 && (
            <tr style={{ background: "var(--bg-low)" }}>
              <th scope="row" colSpan={2} style={{ textAlign: "left" }}>
                {t("Total ({count} employees)", { count: totals.payslip_count })}
              </th>
              <td style={{ ...num, fontWeight: 600 }}>{fmt(totals.monthly_ctc)}</td>
              <td style={{ ...num, fontWeight: 600 }}>{fmt(totals.basic)}</td>
              <td style={{ ...num, fontWeight: 600 }}>{fmt(totals.hra)}</td>
              <td style={{ ...num, fontWeight: 600 }}>
                {fmt((paise(totals.gross_earnings) - paise(totals.basic) - paise(totals.hra)) / 100)}
              </td>
              <td style={{ ...num, fontWeight: 700, color: "var(--success)" }}>{fmt(totals.gross_earnings)}</td>
              <td style={{ ...num, fontWeight: 700, color: "var(--error)" }}>{fmt(totals.employee_deductions)}</td>
              <td style={{ ...num, fontWeight: 700, color: "var(--info)" }}>{fmt(totals.employer_contributions)}</td>
              <td style={{ ...num, fontWeight: 700, color: "var(--success)" }}>{fmt(totals.net_pay)}</td>
              <td />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
