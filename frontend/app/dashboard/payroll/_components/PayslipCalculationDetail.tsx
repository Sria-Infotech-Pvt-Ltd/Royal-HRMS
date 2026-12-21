"use client";

import { useT } from "@/hooks/useI18n";
import { formatPayAmount as fmt } from "@/lib/formatMoney";
import type { EmployeePayslip } from "@/types/payroll";
import type { PayslipCalculationDetails } from "@/types/payrollCtc";

type Line = [string, string | number | null | undefined];

function Lines({ title, lines, tone, footnote }: { title: string; lines: Line[]; tone: string; footnote?: string }) {
  const shown = lines.filter(([, value]) => Number(value ?? 0) !== 0);
  return (
    <div className="min-w-0">
      <h4 className="text-[11px] font-bold uppercase tracking-wider text-[var(--on-variant)] mb-2">{title}</h4>
      {shown.length === 0 && <p className="text-[12px] text-[var(--outline)]">—</p>}
      {shown.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-3 text-[13px] mb-1">
          <span className="text-[var(--on-variant)]">{label}</span>
          <span className="tabular-nums" style={{ color: tone }}>{fmt(value ?? 0)}</span>
        </div>
      ))}
      {footnote && <p className="text-[11px] text-[var(--outline)] mt-2">{footnote}</p>}
    </div>
  );
}

function hasDetails(details: EmployeePayslip["calculation_details"]): details is PayslipCalculationDetails {
  return Boolean(details && "pf" in details);
}

/** One payslip's expanded row: earnings, employee deductions, employer contributions and how PF was calculated, with
 *  the reason for every zero. All figures are the backend's stored ones; nothing is recalculated here. */
export default function PayslipCalculationDetail({ payslip: p, isAttendanceBased }: { payslip: EmployeePayslip; isAttendanceBased: boolean }) {
  const t = useT();
  const d = hasDetails(p.calculation_details) ? p.calculation_details : null;
  const sourceLabels: Record<string, string> = {
    system_default: t("System default"), company: t("Company"), company_code: t("Company code"), employee: t("Employee"),
  };
  const earnings: Line[] = [
    [t("Basic"), p.basic], [t("HRA"), p.hra], [t("Special Allowance"), p.special_allowance],
    ...Object.entries(p.other_earnings ?? {}).map(([name, value]): Line => [name, value]),
    [t("Reimbursements"), p.reimbursements], [t("Bonus"), p.bonus], [t("Adjustments & arrears"), p.adjustments_earning],
  ];
  const deductions: Line[] = [
    [t("PF (Employee)"), p.pf_employee], [t("VPF"), p.vpf_employee], [t("ESI (Employee)"), p.esi_employee],
    [t("Professional Tax"), p.pt_deduction], [t("LWF (Employee)"), p.lwf_employee],
    [d?.tds.estimated ? t("Income tax (TDS, estimated)") : t("Income tax (TDS)"), p.income_tax],
    ...Object.entries(p.other_deductions ?? {}).map(([name, value]): Line => [name, value]),
    [t("Other deductions & recoveries"), p.adjustments_deduction],
    ...(isAttendanceBased ? [[t("LOP Deduction"), p.lop_deduction] as Line] : []),
  ];
  const employer: Line[] = [
    [t("Employer pension (EPS)"), p.pf_eps_employer], [t("Employer PF (EPF)"), p.pf_epf_employer],
    [t("EDLI"), p.edli_employer], [t("PF admin charges"), p.pf_admin_employer], [t("ESI (Employer)"), p.esi_employer],
    [t("LWF (Employer)"), p.lwf_employer], [t("Gratuity provision"), p.gratuity_provision],
  ];
  const facts: [string, string][] = d ? [
    [t("Statutory wages"), fmt(d.statutory_wages.statutory_wages)],
    [t("PF wages (full month)"), fmt(d.pf.pf_wages)],
    [t("PF contribution base"), fmt(d.pf.contribution_base)],
    [t("PF rate (employee / employer)"), `${Number(d.pf.employee_rate)}% / ${Number(d.pf.employer_rate)}%`],
    [t("PF wage ceiling"), d.pf.statutory_rule
      ? t("{amount} from {date}", { amount: fmt(d.pf.statutory_rule.wage_ceiling), date: d.pf.statutory_rule.effective_from })
      : "—"],
    [t("Rate source"), sourceLabels[d.pf.sources?.employee_rate ?? ""] ?? "—"],
    [t("Company code override from"), d.pf.override_effective_from ?? "—"],
    [t("CTC check"), d.ctc.reconciled
      ? t("Gross + included employer contributions = monthly CTC")
      : t("Differs by {amount}", { amount: fmt(d.ctc.difference) })],
  ] : [];
  const reasons = d ? [d.pf.zero_message, d.esi.note, d.pt.note, ...(d.pf.notes ?? [])].filter(Boolean) : [];

  return (
    <div className="grid gap-5 p-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
      <Lines title={t("Earnings")} lines={earnings} tone="var(--on-bg)" />
      <Lines title={t("Employee Deductions")} lines={deductions} tone="var(--error)" />
      <Lines title={t("Employer Contributions")} lines={employer} tone="var(--info)"
        footnote={t("A cost to the company: not deducted from net pay.")} />
      <div className="min-w-0">
        <h4 className="text-[11px] font-bold uppercase tracking-wider text-[var(--on-variant)] mb-2">{t("Calculation Details")}</h4>
        {!d && <p className="text-[12px] text-[var(--warn)]">{t("Calculated by the previous payroll calculation. Recompute to see the details.")}</p>}
        <dl className="text-[12px] space-y-1">
          {facts.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-3">
              <dt className="text-[var(--on-variant)]">{label}</dt>
              <dd className="text-right text-[var(--on-bg)]">{value}</dd>
            </div>
          ))}
        </dl>
        {reasons.length > 0 && (
          <ul className="mt-2 text-[11px] text-[var(--on-variant)] list-disc pl-4 space-y-0.5">
            {reasons.map(reason => <li key={reason}>{reason}</li>)}
          </ul>
        )}
      </div>
    </div>
  );
}
