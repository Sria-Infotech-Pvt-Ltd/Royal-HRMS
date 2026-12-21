"use client";

import type { ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import DateInput from "@/components/shared/DateInput";
import FieldError from "@/components/shared/FieldError";
import { fieldError, isExceptional, type PfDraft } from "@/hooks/useCompanyCodePf";
import type { CompanyCodePfConfig, FieldErrors, PfApplicability, PfContributionBasis } from "@/types/payrollCtc";

interface Props {
  draft: PfDraft;
  errors: FieldErrors;
  config: CompanyCodePfConfig;
  disabled: boolean;
  onChange: <K extends keyof PfDraft>(key: K, value: PfDraft[K]) => void;
}

const INR = new Intl.NumberFormat("en-IN");

function Field({ id, label, hint, error, children }: {
  id: string; label: string; hint?: string; error: string | null; children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="field-label">{label}</label>
      {children}
      {hint && !error && <p className="text-[11px] text-[var(--outline)] mt-1">{hint}</p>}
      <FieldError message={error} />
    </div>
  );
}

/** The company code's PF override. Every select offers "Use system default", which leaves the value to the system. */
export default function PfOverrideFields({ draft, errors, config, disabled, onChange }: Props) {
  const t = useT();
  const exempt = draft.pf_applicability === "exempt";
  const higher = draft.pf_contribution_basis === "higher_wages";
  const rule = config.statutory_rule;
  const ceilingHint = rule
    ? t("Statutory ceiling ₹{amount} from {date}", { amount: INR.format(Number(rule.wage_ceiling)), date: rule.effective_from })
    : undefined;
  const err = (key: string) => fieldError(errors, key);
  const rateOptions = (
    <>
      <option value="">{t("Use system default (12%)")}</option>
      <option value="12">12%</option>
      <option value="10">{t("10% (notified establishments only)")}</option>
    </>
  );

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
      <Field id="pf-applicability" label={t("PF Applicable")} error={err("pf_applicability")}>
        <select id="pf-applicability" className="field-select w-full" disabled={disabled} value={draft.pf_applicability}
          onChange={e => onChange("pf_applicability", e.target.value as PfApplicability)}>
          <option value="inherit">{t("Use system default (applicable)")}</option>
          <option value="applicable">{t("Applicable")}</option>
          <option value="exempt">{t("Legally exempt")}</option>
        </select>
      </Field>
      <Field id="pf-employee-rate" label={t("Employee Rate")} error={err("pf_employee_rate")}>
        <select id="pf-employee-rate" className="field-select w-full" disabled={disabled || exempt}
          value={draft.pf_employee_rate ?? ""} onChange={e => onChange("pf_employee_rate", e.target.value || null)}>
          {rateOptions}
        </select>
      </Field>
      <Field id="pf-employer-rate" label={t("Employer Rate")} error={err("pf_employer_rate")}>
        <select id="pf-employer-rate" className="field-select w-full" disabled={disabled || exempt}
          value={draft.pf_employer_rate ?? ""} onChange={e => onChange("pf_employer_rate", e.target.value || null)}>
          {rateOptions}
        </select>
      </Field>
      <Field id="pf-basis" label={t("Contribution Basis")} hint={ceilingHint} error={err("pf_contribution_basis")}>
        <select id="pf-basis" className="field-select w-full" disabled={disabled || exempt}
          value={draft.pf_contribution_basis}
          onChange={e => {
            const basis = e.target.value as PfContributionBasis;
            onChange("pf_contribution_basis", basis);
            if (basis !== "higher_wages") onChange("pf_wage_ceiling", null);
          }}>
          <option value="">{t("Use system default (statutory capped wages)")}</option>
          <option value="statutory">{t("Statutory capped wages")}</option>
          <option value="higher_wages">{t("Approved higher wages")}</option>
        </select>
      </Field>
      {higher && (
        <Field id="pf-higher-cap" label={t("Higher-wage cap (₹)")} hint={t("Leave blank for no cap")}
          error={err("pf_wage_ceiling")}>
          <input id="pf-higher-cap" type="number" min={0} step="1" inputMode="numeric" className="field-input w-full"
            disabled={disabled} value={draft.pf_wage_ceiling ?? ""}
            onChange={e => onChange("pf_wage_ceiling", e.target.value === "" ? null : e.target.value)} />
        </Field>
      )}
      <Field id="pf-in-ctc" label={t("Employer PF Included in CTC")} error={err("employer_pf_in_ctc")}>
        <select id="pf-in-ctc" className="field-select w-full" disabled={disabled}
          value={draft.employer_pf_in_ctc === null ? "" : String(draft.employer_pf_in_ctc)}
          onChange={e => onChange("employer_pf_in_ctc", e.target.value === "" ? null : e.target.value === "true")}>
          <option value="">{t("Use system default")}</option>
          <option value="true">{t("Included in CTC")}</option>
          <option value="false">{t("Over and above CTC")}</option>
        </select>
      </Field>
      <Field id="pf-effective-from" label={`${t("Effective From")} *`} error={err("effective_from")}
        hint={config.last_released_payroll_end
          ? t("After {date}, the last released payroll", { date: config.last_released_payroll_end }) : undefined}>
        <DateInput id="pf-effective-from" className="field-input w-full" required disabled={disabled}
          value={draft.effective_from} onChange={value => onChange("effective_from", value)} />
      </Field>
      <div className="sm:col-span-2">
        <Field id="pf-reason" error={err("override_reason")}
          label={isExceptional(draft) ? `${t("Override Reason")} *` : t("Override Reason")}
          hint={isExceptional(draft) ? t("Required for a non-standard configuration: give the approval reference.") : undefined}>
          <textarea id="pf-reason" rows={2} maxLength={500} className="field-input w-full" disabled={disabled}
            value={draft.override_reason} onChange={e => onChange("override_reason", e.target.value)} />
        </Field>
      </div>
    </div>
  );
}
