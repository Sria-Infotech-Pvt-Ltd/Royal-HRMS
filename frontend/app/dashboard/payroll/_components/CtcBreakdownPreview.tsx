"use client";

import { useT } from "@/hooks/useI18n";
import { previewLineCode } from "@/lib/payBreakupFromEngine";
import type { CtcPreview, CtcPreviewRow } from "@/types/payrollCtc";

interface Props {
  preview: CtcPreview | null;
  loading: boolean;
  error: string | null;
  /** Line codes ticked in Payroll Configuration > Basic Pay Editor Fields; other employer and deduction rows are hidden. */
  visibleLineCodes: readonly string[];
}

const rupees = (amount: string | number) =>
  `₹${Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function Section({ title, rows, note }: { title: string; rows: CtcPreviewRow[]; note?: (row: CtcPreviewRow) => string }) {
  const t = useT();
  const shown = rows.filter(row => Number(row.monthly) !== 0);
  if (shown.length === 0) return null;
  return (
    <table className="w-full text-[12px]" aria-label={title}>
      <thead>
        <tr className="text-[var(--on-variant)]">
          <th scope="col" className="text-left font-semibold py-1">{title}</th>
          <th scope="col" className="text-right font-semibold py-1">{t("Monthly")}</th>
          <th scope="col" className="text-right font-semibold py-1">{t("Annual")}</th>
        </tr>
      </thead>
      <tbody>
        {shown.map(row => (
          <tr key={row.key} className="border-t border-[var(--outline-v)]">
            <td className="py-1 text-[var(--on-bg)]">
              {row.label}
              {note && note(row) && <span className="ml-1 text-[10px] text-[var(--outline)]">({note(row)})</span>}
            </td>
            <td className="py-1 text-right tabular-nums">{rupees(row.monthly)}</td>
            <td className="py-1 text-right tabular-nums">{rupees(row.annual)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The backend's CTC breakdown for the Update CTC dialog: compensation summary, earnings, employer contributions and
 *  employee deductions, monthly and annual. Net pay is marked estimated while the employee's tax declaration is missing. */
export default function CtcBreakdownPreview({ preview, loading, error, visibleLineCodes }: Props) {
  const t = useT();
  if (error) {
    return <div className="alert alert-error" role="alert" style={{ marginBottom: 0 }}><i className="ti ti-alert-circle" aria-hidden /><span>{error}</span></div>;
  }
  if (!preview) {
    return loading
      ? <p className="text-[12px] text-[var(--outline)]"><i className="ti ti-loader-2 animate-spin" aria-hidden /> {t("Calculating…")}</p>
      : <p className="text-[12px] text-[var(--outline)]">{t("Enter the annual CTC to see the breakdown.")}</p>;
  }
  const s = preview.summary;
  const problems = preview.issues.filter(issue => issue.severity !== "info");
  // Structure earnings always show (as in the Basic Pay editor); employer and deduction rows follow the setting.
  const isShown = (section: "employer" | "deduction") => (row: CtcPreviewRow) => {
    const code = previewLineCode(section, row.key);
    return code === undefined || visibleLineCodes.includes(code);
  };
  const employerRows = preview.employer_contributions.filter(isShown("employer"));
  const deductionRows = preview.employee_deductions.filter(isShown("deduction"));
  const hasHiddenAmounts = [
    ...preview.employer_contributions.filter(row => !isShown("employer")(row)),
    ...preview.employee_deductions.filter(row => !isShown("deduction")(row)),
  ].some(row => Number(row.monthly) !== 0);
  const summary: [string, string, string][] = [
    [t("Monthly CTC (fixed)"), rupees(s.monthly_fixed_ctc), rupees(s.annual_fixed_ctc)],
    [t("Gross pay"), rupees(s.gross_monthly), rupees(s.gross_annual)],
    [t("Employee deductions"), rupees(s.employee_deductions_monthly), rupees(s.employee_deductions_annual)],
    [t("Employer contributions"), rupees(s.employer_contributions_monthly), rupees(s.employer_contributions_annual)],
  ];

  return (
    <section aria-labelledby="ctc-preview-title" aria-busy={loading}
      className="rounded-[var(--radius)] border border-[var(--outline-v)] bg-[var(--bg-low)] p-3 space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="ctc-preview-title" className="text-[13px] font-semibold text-[var(--on-bg)]">
          {t("Compensation Summary")} {loading && <i className="ti ti-loader-2 animate-spin text-[var(--outline)]" aria-hidden />}
        </h3>
        <span className="text-[11px] text-[var(--outline)]">{t("Structure: {name}", { name: preview.structure.name })}</span>
      </div>
      <table className="w-full text-[12px]">
        <tbody>
          {summary.map(([label, monthly, annual]) => (
            <tr key={label}>
              <th scope="row" className="text-left font-medium text-[var(--on-variant)] py-0.5">{label}</th>
              <td className="text-right tabular-nums">{monthly}</td>
              <td className="text-right tabular-nums">{annual}</td>
            </tr>
          ))}
          <tr className="border-t border-[var(--outline-v)]">
            <th scope="row" className="text-left font-semibold text-[var(--on-bg)] py-1">
              {t("Net pay")}
              {s.net_is_estimated && <span className="ml-2 text-[10px] font-semibold text-[var(--warn)]">{t("Estimated: no tax declaration")}</span>}
            </th>
            <td className="text-right font-semibold tabular-nums">{rupees(s.net_monthly)}</td>
            <td className="text-right font-semibold tabular-nums">{rupees(s.net_annual)}</td>
          </tr>
        </tbody>
      </table>
      {Number(s.annual_variable_pay) > 0 && (
        <p className="text-[11px] text-[var(--on-variant)]">{t("Variable pay {amount} a year is paid separately, not in monthly pay.", { amount: rupees(s.annual_variable_pay) })}</p>
      )}
      <Section title={t("Earnings")} rows={preview.earnings} />
      <Section title={t("Employer Contributions")} rows={employerRows}
        note={row => (row.included_in_ctc ? t("in CTC") : t("over CTC"))} />
      <Section title={t("Employee Deductions")} rows={deductionRows}
        note={row => (row.estimated ? t("estimated") : "")} />
      <p className="text-[11px] text-[var(--outline)]">{t("Employer contributions are a cost to the company: they are never deducted from net pay.")}</p>
      {hasHiddenAmounts && (
        <p className="text-[11px] text-[var(--outline)]">{t("Rows switched off in Basic Pay Editor Fields are hidden here but still counted in the totals.")}</p>
      )}
      {problems.length > 0 && (
        <ul className="text-[11px] text-[var(--warn)] list-disc pl-4">
          {problems.map(issue => <li key={issue.code}>{issue.message}</li>)}
        </ul>
      )}
    </section>
  );
}
