"use client";

// Update CTC > review before saving: the salary history as it will be, and every calculated payroll period the change
// touches with old and revised figures. The figures come from the server (services_salary_impact); nothing is worked out here.

import { useT } from "@/hooks/useI18n";
import { arrearsTotal } from "@/hooks/useSalaryImpact";
import { formatDate } from "@/lib/formatDate";
import type { AffectedPeriod, ImpactChoices, SalaryImpact } from "@/types/salaryHistory";

interface Props {
  impact: SalaryImpact;
  choices: ImpactChoices;
  onChange: (choices: ImpactChoices) => void;
}

const MONTHS_OFFERED = 3;
const cell = { padding: "6px 8px", textAlign: "right" as const, whiteSpace: "nowrap" as const };
const firstCell = { ...cell, textAlign: "left" as const };
const muted = { fontSize: 11, color: "var(--on-variant)" };

const rupees = (amount: string) => `₹${Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const signed = (amount: string) => (Number(amount) > 0 ? `+${rupees(amount)}` : Number(amount) < 0 ? `-${rupees(String(-Number(amount)))}` : "—");
const monthLabel = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "numeric" });

function followingMonths(firstDay: string): string[] {
  const [year, month] = firstDay.split("-").map(Number);
  return Array.from({ length: MONTHS_OFFERED }, (_, index) => {
    const zeroBased = month - 1 + index;
    return `${year + Math.floor(zeroBased / 12)}-${String((zeroBased % 12) + 1).padStart(2, "0")}-01`;
  });
}

export default function SalaryImpactReview({ impact, choices, onChange }: Props) {
  const t = useT();
  const { periods, timeline } = impact;
  const total = arrearsTotal(impact, choices.arrears);
  const hasReleased = periods.some(period => period.state === "released" && Number(period.arrears_amount) !== 0);
  const stateLabel = {
    draft: t("Not released"), approved: t("Approved, not released"), released: t("Released"),
  } as const;

  const isChosen = (period: AffectedPeriod) =>
    (period.state === "released" ? choices.arrears : choices.recompute).includes(period.cycle_id);
  const canChoose = (period: AffectedPeriod) =>
    period.state === "released" ? Number(period.arrears_amount) !== 0 : period.can_recompute;
  function toggle(period: AffectedPeriod) {
    const key = period.state === "released" ? "arrears" : "recompute";
    const chosen = choices[key];
    onChange({
      ...choices,
      [key]: chosen.includes(period.cycle_id) ? chosen.filter(id => id !== period.cycle_id) : [...chosen, period.cycle_id],
    });
  }
  const actionLabel = (period: AffectedPeriod) => {
    if (period.state !== "released") return t("Recompute");
    return Number(period.arrears_amount) < 0 ? t("Recover") : t("Pay arrears");
  };

  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 12 }} aria-label={t("Review of this change")}>
      <div>
        <div className="field-label">{t("Salary history after saving")}</div>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
            <tbody>
              {timeline.map(row => (
                <tr key={row.effective_from} style={{ borderTop: "1px solid var(--outline-v)", fontWeight: row.is_new ? 600 : 400 }}>
                  <td style={firstCell}>
                    {row.effective_to
                      ? t("{start} to {end}", { start: formatDate(row.effective_from, "/"), end: formatDate(row.effective_to, "/") })
                      : t("{start} onwards", { start: formatDate(row.effective_from, "/") })}
                    {row.is_new && <span className="badge badge-info" style={{ marginLeft: 8 }}>{t("New")}</span>}
                  </td>
                  <td style={cell}>{rupees(row.annual_ctc)}{t("/year")}</td>
                  <td style={cell}>{rupees(row.monthly_ctc)}{t("/month")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {impact.replaces_record && (
          <p style={muted}>{t("The record that starts on this date is replaced. It stays in the history with its original values.")}</p>
        )}
      </div>

      {periods.length > 0 && (
        <div>
          <div className="field-label">{t("Payroll already calculated for this period")}</div>
          <p style={muted}>{t("Released payslips are never changed. Any difference is paid or recovered in a later payroll.")}</p>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
              <thead>
                <tr style={{ color: "var(--on-variant)" }}>
                  <th scope="col" style={firstCell}>{t("Period")}</th>
                  <th scope="col" style={cell}>{t("Gross pay")}</th>
                  <th scope="col" style={cell}>{t("Deductions")}</th>
                  <th scope="col" style={cell}>{t("Employer contributions")}</th>
                  <th scope="col" style={cell}>{t("Net pay")}</th>
                  <th scope="col" style={firstCell}>{t("Action")}</th>
                </tr>
              </thead>
              <tbody>
                {periods.map(period => (
                  <tr key={period.cycle_id} style={{ borderTop: "1px solid var(--outline-v)", verticalAlign: "top" }}>
                    <td style={{ ...firstCell, whiteSpace: "normal", minWidth: 130 }}>
                      <strong>{monthLabel(period.cycle_start)}</strong>
                      <div style={muted}>{stateLabel[period.state]}</div>
                      {period.note && <div style={{ ...muted, color: "var(--warn)" }}>{period.note}</div>}
                    </td>
                    {(["gross_earnings", "total_deductions", "employer_contributions_total", "net_pay"] as const).map(name => (
                      <td key={name} style={cell}>
                        <div style={muted}>{rupees(period.old[name])}</div>
                        <div>{rupees(period.revised[name])}</div>
                        <div style={{ fontWeight: 600 }}>{signed(period.difference[name])}</div>
                      </td>
                    ))}
                    <td style={firstCell}>
                      {canChoose(period) ? (
                        <label style={{ display: "inline-flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                          <input type="checkbox" checked={isChosen(period)} onChange={() => toggle(period)}
                            aria-label={`${actionLabel(period)} ${monthLabel(period.cycle_start)}`} />
                          {actionLabel(period)}
                        </label>
                      ) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={muted}>{t("Each amount shows the present figure, the revised figure and the difference.")}</p>
        </div>
      )}

      {hasReleased && impact.arrears_month && (
        <div className="form-row cols-2">
          <div className="field-group">
            <label className="field-label" htmlFor="arrears-month">{t("Add the difference to payroll of")}</label>
            <select id="arrears-month" className="field-input field-select" value={choices.arrearsMonth} disabled={choices.arrears.length === 0}
              onChange={event => onChange({ ...choices, arrearsMonth: event.target.value })}>
              {followingMonths(impact.arrears_month).map(month => <option key={month} value={month}>{monthLabel(month)}</option>)}
            </select>
          </div>
          <div className="field-group">
            <span className="field-label">{Number(total) < 0 ? t("Total to recover (net)") : t("Total arrears (net)")}</span>
            <strong style={{ fontSize: 16 }}>{rupees(String(Math.abs(Number(total))))}</strong>
          </div>
          <p style={{ ...muted, gridColumn: "1 / -1" }}>
            {t("The net difference is paid. PF, ESI, professional tax and income tax differences are recorded for the payroll team to include in the statutory returns.")}
          </p>
        </div>
      )}
    </section>
  );
}
