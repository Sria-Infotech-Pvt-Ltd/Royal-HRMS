"use client";

import { useT } from "@/hooks/useI18n";
import type { PayrollSettings } from "@/types/payroll";

type PolicyKey = "ctc_includes_employer_pf" | "ctc_includes_employer_esi" | "ctc_includes_gratuity" | "ctc_includes_edli_admin";

interface Props {
  draft: Partial<PayrollSettings>;
  /** Only a settings administrator may change what CTC includes (the server refuses anyone else). */
  canEdit: boolean;
  onChange: (key: PolicyKey, value: boolean) => void;
}

/** Which employer costs Annual CTC already contains. Gross pay = monthly fixed CTC − the costs switched on here; a
 *  cost switched off is paid over and above CTC. Never deducted from the employee's net pay either way. */
export default function CtcPolicySection({ draft, canEdit, onChange }: Props) {
  const t = useT();
  const rows: [PolicyKey, string, string][] = [
    // Each description says what "off" does: PF, ESI and gratuity are still calculated (on top of CTC); EDLI and PF admin
    // charges are then not charged to employees at all (services_payroll_engine). Whether ESI applies is Statutory Config.
    ["ctc_includes_employer_pf", t("Employer PF (EPF + EPS)"),
      t("Off: the company pays its PF share on top of CTC; PF is still calculated. A company code can override this.")],
    ["ctc_includes_employer_esi", t("Employer ESI"),
      t("Whether ESI applies is set per state in Statutory Config; this only decides if the employer's share comes out of CTC.")],
    ["ctc_includes_gratuity", t("Gratuity provision"), t("Monthly accrual at the gratuity rate. Off: a company cost on top of CTC.")],
    ["ctc_includes_edli_admin", t("EDLI and PF admin charges"),
      t("On: charged to each employee out of CTC. Off: not charged to employees; the company pays them with the monthly PF challan.")],
  ];
  return (
    <fieldset className="px-5 py-5 border-b border-[var(--outline-v)]" disabled={!canEdit}>
      <legend className="sr-only">{t("What Annual CTC Includes")}</legend>
      <div className="text-[12px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--on-variant)" }}>{t("What Annual CTC Includes")}</div>
      <p className="text-[11px] mb-3" style={{ color: "var(--outline)" }}>
        {t("Gross pay is the monthly fixed CTC minus the employer costs switched on here. Changing this changes every employee's gross and net pay from the next calculation.")}
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {rows.map(([key, label, description]) => {
          const value = draft[key] ?? false;
          return (
            <div key={key} className="flex items-center justify-between gap-3 py-3 px-4 rounded-xl" style={{ background: "var(--bg-low)" }}>
              <div className="min-w-0">
                <div id={`${key}-label`} className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>{label}</div>
                <div className="text-[11px] mt-0.5" style={{ color: "var(--outline)" }}>{description}</div>
              </div>
              {/* Tailwind 2.2 only emits bg-/border- arbitrary values with a `color:` hint: bg-[var(--x)] produces no CSS,
                  which left the switch track invisible. */}
              <button type="button" role="switch" aria-checked={value} aria-labelledby={`${key}-label`}
                onClick={() => onChange(key, !value)}
                className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors disabled:opacity-50 ${value ? "bg-[color:var(--primary)] border-[color:var(--primary)]" : "bg-[color:var(--bg-high)] border-[color:var(--outline)]"}`}>
                <span className={`inline-block h-4 w-4 rounded-full shadow transition-transform ${value ? "translate-x-6" : "translate-x-1"}`} style={{ background: "var(--surface)" }} />
              </button>
            </div>
          );
        })}
      </div>
      {!canEdit && (
        <p className="text-[11px] mt-3" style={{ color: "var(--outline)" }}>{t("Only a settings administrator can change what CTC includes.")}</p>
      )}
    </fieldset>
  );
}
