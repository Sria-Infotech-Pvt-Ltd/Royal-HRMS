"use client";

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useT } from "@/hooks/useI18n";

export interface BasicPayDraft {
  tax_regime: string;
  payment_method: string;
}

export const EMPTY_BASIC_PAY: BasicPayDraft = { tax_regime: "new", payment_method: "bank_transfer" };

const PAYMENT_METHODS = [["bank_transfer", "Bank Transfer – NEFT"], ["cheque", "Cheque"], ["cash", "Cash"]];

interface Breakdown {
  basic: number; hra: number; special_allowance: number; other_earnings: Record<string, number>;
  gross_earnings: number; employer_pf: number; employer_eps: number; gratuity_provision: number;
  employer_esi: number; total_employer_contributions: number; employee_pf: number; employee_esi: number;
  pt_deduction: number; total_deductions: number; monthly_cost_to_company: number;
  annual_cost_to_company: number; net_pay: number;
}

const INR = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
// A minus sign in front of a currency figure reads as "this went wrong" to
// most users — QA report #49 flagged "Rs -1,800" specifically. Parentheses
// are the standard accounting convention for a deduction/negative amount.
const INR_DEDUCTION = (n: number) => `(₹${Math.round(Math.abs(n)).toLocaleString("en-IN")})`;

interface Props {
  annualCtc: string;
  salaryStructureId: string;
  branchName: string;
  /** Tax regime and payment method are kept in a hire's draft only. Leave both out (Edit full record) and they are not shown. */
  value?: BasicPayDraft;
  onChange?: (next: BasicPayDraft) => void;
}

// Live-computed via the salary preview endpoint, which runs the payroll engine itself (backend services_ctc_preview.py),
// so these figures match the payslip for a full month.
export default function BasicPayStep({ annualCtc, salaryStructureId, branchName, value, onChange }: Props) {
  const t = useT();
  const [breakdown, setBreakdown] = useState<Breakdown | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!annualCtc) { setBreakdown(null); return; }
    setLoading(true);
    clientApi.post<{ data: Breakdown }>(API.payroll.salaryPreview, {
      annual_ctc: annualCtc,
      ...(salaryStructureId ? { salary_structure: salaryStructureId } : {}),
      // Without this, the backend has no branch to resolve a state/
      // StatutoryConfig from, so Professional Tax (and metro-HRA) silently
      // computed as if there were none — always ₹0 PT regardless of the
      // employee's actual work location (UAT-011).
      ...(branchName ? { branch_name: branchName } : {}),
    })
      .then(r => setBreakdown(r.data?.data ?? null))
      .catch(() => setBreakdown(null))
      .finally(() => setLoading(false));
  }, [annualCtc, salaryStructureId, branchName]);

  // This step has no earnings-override UI of its own (unlike the standalone
  // Basic Pay modal's useBasicPayEditor), so the "Annual cost to company"
  // shown here should always just be the CTC that was typed -- never the
  // preview breakdown's monthly_cost_to_company * 12, which drifts from it
  // whenever annual_ctc isn't evenly divisible by 12 (the preview rounds
  // each component to a whole monthly rupee first; 400000 -> 399996). What
  // actually gets saved on submit is always the literal typed annual_ctc
  // (see HireWizardClient.tsx/EditRecordModal.tsx), so this display should
  // match that, not the breakdown's own lossy recomputation.
  const enteredCtc = Number(annualCtc);
  const annualCostToCompany = enteredCtc > 0
    ? Math.round(enteredCtc)
    : (breakdown ? Math.round(breakdown.monthly_cost_to_company) * 12 : 0);

  if (!annualCtc) {
    return (
      <div className="mstep on">
        <div className="hint">
          {t("Set an Annual fixed CTC on the Employment step first — the earnings breakdown estimates from that.")}
        </div>
      </div>
    );
  }

  return (
    <div className="mstep on">

      {loading && <p className="text-[12.5px]" style={{ color: "var(--on-variant)" }}>{t("Estimating…")}</p>}

      {breakdown && (
        <>
          <div className="hw-section">{t("Earnings")}</div>
          <table className="w-full text-[13px] mb-5" style={{ borderCollapse: "collapse" }}>
            <tbody>
              <Row label="Basic Pay" value={breakdown.basic} />
              <Row label="House Rent Allowance" value={breakdown.hra} />
              {Object.entries(breakdown.other_earnings).map(([name, amt]) => <Row key={name} label={name} value={amt} />)}
              <Row label="Special Allowance" value={breakdown.special_allowance} />
              <Row label="Monthly gross" value={breakdown.gross_earnings} bold />
            </tbody>
          </table>

          <div className="divider" />
          <div className="hw-section">{t("Employer contributions")}</div>
          <table className="w-full text-[13px] mb-5" style={{ borderCollapse: "collapse" }}>
            <tbody>
              <Row label="Employer PF (EPF)" value={breakdown.employer_pf} />
              <Row label="Employer Pension (EPS)" value={breakdown.employer_eps} />
              <Row label="Gratuity Provision" value={breakdown.gratuity_provision} />
              <Row label="Employer ESI" value={breakdown.employer_esi} />
            </tbody>
          </table>

          <div className="divider" />
          <div className="hw-section">{t("Statutory deductions")}</div>
          <table className="w-full text-[13px] mb-5" style={{ borderCollapse: "collapse" }}>
            <tbody>
              <Row label="Employee PF" value={breakdown.employee_pf} />
              <Row label="Employee ESI" value={breakdown.employee_esi} />
              <Row label="Professional Tax" value={breakdown.pt_deduction} />
            </tbody>
          </table>

          <div className="rounded-lg p-3.5 space-y-1.5 mb-5" style={{ background: "var(--bg-low)" }}>
            <SummaryRow label="Monthly gross — paid to the employee" value={breakdown.gross_earnings} />
            <SummaryRow label="Employer contributions — on top of gross" value={breakdown.total_employer_contributions} />
            <SummaryRow label="Monthly cost to company" value={breakdown.monthly_cost_to_company} />
            {/* Derived from the ROUNDED monthly figure directly above (not
                the backend's own separately-rounded annual_cost_to_company)
                so what's on screen is always internally consistent —
                QA report #49: "54,012 x 12 = 6,48,144" (what a user would
                manually check) didn't match the displayed "6,48,138". */}
            <SummaryRow label="Annual cost to company" value={annualCostToCompany} />
            <SummaryRow label="Statutory deductions" formatted={INR_DEDUCTION(breakdown.total_deductions)} />
            <SummaryRow label="Net take-home before income tax" value={breakdown.net_pay} bold />
          </div>
          <div className="divider" />
        </>
      )}

      {value && onChange && (
      <>
      <div className="hw-section">{t("Employee declarations")}</div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block text-[12.5px] font-semibold mb-1.5">{t("Tax regime")}</label>
          <select value={value.tax_regime} onChange={e => onChange({ ...value, tax_regime: e.target.value })}
            className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--outline-v)] text-[13px] bg-[var(--surface)] cursor-pointer">
            <option value="new">{t("New regime (115BAC)")}</option>
            <option value="old">{t("Old regime")}</option>
          </select>
        </div>
        <div>
          <label className="block text-[12.5px] font-semibold mb-1.5">{t("Payment method")}</label>
          <select value={value.payment_method} onChange={e => onChange({ ...value, payment_method: e.target.value })}
            className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--outline-v)] text-[13px] bg-[var(--surface)] cursor-pointer">
            {PAYMENT_METHODS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </div>
      </div>
      </>
      )}
    </div>
  );
}

function Row({ label, value, bold }: { label: string; value: number; bold?: boolean }) {
  const t = useT();
  return (
    <tr style={{ borderTop: "1px solid var(--outline-v)" }}>
      <td style={{ padding: "7px 0", fontWeight: bold ? 700 : 400 }}>{t(label)}</td>
      <td style={{ padding: "7px 0", textAlign: "right", fontWeight: bold ? 700 : 400 }}>{INR(value)}</td>
    </tr>
  );
}

function SummaryRow({ label, value, formatted, bold }: { label: string; value?: number; formatted?: string; bold?: boolean }) {
  const t = useT();
  return (
    <div className="flex justify-between text-[12.5px]" style={{ fontWeight: bold ? 700 : 400 }}>
      <span style={{ color: bold ? "var(--on-bg)" : "var(--on-variant)" }}>{t(label)}</span>
      <span>{formatted ?? INR(value ?? 0)}</span>
    </div>
  );
}
