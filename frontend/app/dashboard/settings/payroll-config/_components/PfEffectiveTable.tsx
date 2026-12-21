"use client";

import { useT } from "@/hooks/useI18n";
import type { CompanyCodePfConfig, PfRevision, SourcedValue } from "@/types/payrollCtc";

const INR = new Intl.NumberFormat("en-IN");

function SourceChip({ source }: { source: string }) {
  const t = useT();
  const labels: Record<string, string> = {
    system_default: t("System default"), company: t("Company"), company_code: t("Company code"),
    employee: t("Employee"), statutory: t("Statutory"),
  };
  const custom = source === "company_code" || source === "employee";
  return (
    <span className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded border ${custom
      ? "text-[var(--primary)] border-[var(--primary)] bg-[var(--primary-c)]"
      : "text-[var(--on-variant)] border-[var(--outline-v)] bg-[var(--bg-mid)]"}`}>
      {labels[source] ?? source}
    </span>
  );
}

function revisionSummary(revision: PfRevision, t: ReturnType<typeof useT>): string {
  const s = revision.settings;
  if (s.pf_applicability === "exempt") return t("Legally exempt");
  const parts: string[] = [];
  if (s.pf_employee_rate) parts.push(t("Employee {rate}%", { rate: s.pf_employee_rate }));
  if (s.pf_employer_rate) parts.push(t("Employer {rate}%", { rate: s.pf_employer_rate }));
  if (s.pf_contribution_basis === "higher_wages") parts.push(t("Approved higher wages"));
  if (s.employer_pf_in_ctc === false) parts.push(t("Over and above CTC"));
  if (s.employer_pf_in_ctc === true) parts.push(t("Included in CTC"));
  return parts.length ? parts.join(" · ") : t("System defaults");
}

/** What payroll uses for this company code today, value by value with where it comes from, and the dated history. */
export default function PfEffectiveTable({ config }: { config: CompanyCodePfConfig }) {
  const t = useT();
  const e = config.effective;
  const money = (field: SourcedValue<string | null>) => (field.value ? `₹${INR.format(Number(field.value))}` : "—");
  const rows: [string, string, string][] = [
    [t("PF Applicable"), e.applicable.value ? t("Yes") : t("No (exempt)"), e.applicable.source],
    [t("Employee Rate"), `${Number(e.employee_rate.value)}%`, e.employee_rate.source],
    [t("Employer Rate"), `${Number(e.employer_rate.value)}%`, e.employer_rate.source],
    [t("Contribution Basis"), e.contribution_basis.value === "higher_wages" ? t("Approved higher wages")
      : t("Statutory capped wages"), e.contribution_basis.source],
    [t("Statutory Wage Ceiling"), money(e.wage_ceiling), e.wage_ceiling.source],
    [t("Pension Wage Ceiling"), money(e.pension_wage_ceiling), e.pension_wage_ceiling.source],
    [t("EPS Rate"), `${e.eps_rate.value}%`, e.eps_rate.source],
    [t("EDLI / Admin Rate"), `${e.edli_rate.value}% / ${e.admin_rate.value}%`, e.edli_rate.source],
    [t("Employer PF Included in CTC"), e.employer_pf_in_ctc.value ? t("Included in CTC") : t("Over and above CTC"),
      e.employer_pf_in_ctc.source],
  ];
  const history = [...config.history].reverse();

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <section aria-labelledby="pf-effective-title" className="rounded-xl border border-[var(--outline-v)] overflow-hidden">
        <h4 id="pf-effective-title" className="px-4 py-2.5 text-[12px] font-bold uppercase tracking-wider text-[var(--on-variant)] bg-[var(--bg-mid)]">
          {t("In effect on {date}", { date: config.as_of })}
        </h4>
        <table className="w-full text-[13px]">
          <tbody className="divide-y divide-[var(--outline-v)]">
            {rows.map(([label, value, source]) => (
              <tr key={label}>
                <th scope="row" className="text-left font-medium text-[var(--on-variant)] px-4 py-2">{label}</th>
                <td className="px-2 py-2 text-[var(--on-bg)] font-semibold">{value}</td>
                <td className="px-4 py-2 text-right"><SourceChip source={source} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="px-4 py-2 text-[11px] text-[var(--outline)]">
          {t("VPF is set per employee in Salary Setup. Ceilings follow the statutory notification and are dated.")}
        </p>
      </section>
      <section aria-labelledby="pf-history-title" className="rounded-xl border border-[var(--outline-v)] overflow-hidden">
        <h4 id="pf-history-title" className="px-4 py-2.5 text-[12px] font-bold uppercase tracking-wider text-[var(--on-variant)] bg-[var(--bg-mid)]">
          {t("History")}
        </h4>
        {history.length === 0 ? (
          <p className="px-4 py-4 text-[13px] text-[var(--outline)]">{t("No override saved: system defaults apply.")}</p>
        ) : (
          <ol className="divide-y divide-[var(--outline-v)] max-h-72 overflow-y-auto">
            {history.map(revision => (
              <li key={revision.id} className="px-4 py-2.5 text-[13px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-[var(--on-bg)]">{t("From {date}", { date: revision.effective_from })}</span>
                  {revision.effective_from > config.as_of && (
                    <span className="text-[11px] font-semibold text-[var(--warn)]">{t("Scheduled")}</span>
                  )}
                </div>
                <div className="text-[var(--on-variant)]">{revisionSummary(revision, t)}</div>
                {revision.reason && <div className="text-[12px] text-[var(--outline)] break-words">{revision.reason}</div>}
                {revision.created_by && (
                  <div className="text-[11px] text-[var(--outline)]">{t("Saved by {name}", { name: revision.created_by })}</div>
                )}
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
