"use client";

// The branded payslip document — shared by My Payslips (employee) and the HR
// payslip view (Payroll → run → employee). Renders the SAVED payslip values
// only; nothing is recalculated here. Zero amounts are hidden from the
// breakdown rows (as before) but totals always show, including ₹0.

import { additionsOutsideGross, adjustmentRows, amountPayable, earnedRows, hiddenComponents, paidDays, type AdjustmentItem, type PayslipDayBreakdown, type SavedEarnedComponent } from "@/lib/payslipLayout";
import { excludedWeekdaysLabel } from "@/types/payroll";

export interface PayslipDocData {
  cycle_start: string;
  pay_date: string;
  basic: string;
  hra: string;
  special_allowance: string;
  bonus: string;
  other_earnings: Record<string, number>;
  other_deductions?: Record<string, number>;
  reimbursements: string;
  gross_earnings: string;
  total_working_days: number;
  lop_days: string;
  day_breakdown?: PayslipDayBreakdown | null;
  lop_deduction: string;
  /** LOP divisor saved with the payslip (absent on older payslips: working days). */
  salary_days_basis?: string;
  salary_days?: number;
  /** Calendar days basis: non-payable weekdays left out of the salary days. */
  salary_excluded_weekdays?: string[];
  /** False: the branch records LOP but does not deduct it. */
  lop_deduction_enabled?: boolean;
  pf_employee: string;
  esi_employee: string;
  pt_deduction: string;
  lwf_employee: string;
  /** One-time adjustments (itemised when the payslip saved them). */
  adjustments_earning?: string;
  adjustments_deduction?: string;
  adjustment_items?: AdjustmentItem[];
  total_deductions: string;
  net_pay: string;
  /** Component-wise earned salary: earned amounts saved per component (no LOP line). */
  earned_components?: SavedEarnedComponent[];
  proration_method?: string;
  /** Performance Allowance withholding (branch option): Final = Net − withheld + released. */
  pa_withheld?: string | null;
  pa_released?: string | null;
  final_payable?: string | null;
  amount_payable?: string;
  /** Payslip components switched off (server-resolved: branch setting, else company). */
  payslip_hidden?: string[] | null;
}

/** A detail cell under the letterhead: [label, value] or [label, value, payslip component that hides it]. */
export type PayslipStripCell = [string, string] | [string, string, string];

export interface PayslipCompany {
  company_name:   string;
  address:        string;
  city:           string;
  state:          string;
  pin_code:       string;
  cin:            string;
  official_phone: string;
  logo_url?:      string | null;
  logo?:          string | null;
}

export const INR = (n: string | number) =>
  "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 0 });

export const fmtDate = (d: string) =>
  new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

export const fmtMonth = (d: string) =>
  new Date(d).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

function EarningRow({ label, value }: { label: string; value: string | number }) {
  const n = Number(value);
  if (n === 0) return null;
  return (
    <div className="flex justify-between items-start gap-3 py-2 border-b border-[var(--outline-v)] last:border-0">
      <span className="text-sm min-w-0 break-words" style={{ color: "var(--on-variant)" }}>{label}</span>
      <span className="text-sm font-semibold shrink-0 whitespace-nowrap text-right" style={{ color: "var(--on-bg)", fontVariantNumeric: "tabular-nums" }}>{INR(n)}</span>
    </div>
  );
}

function DeductionRow({ label, value, highlight }: { label: string; value: string | number; highlight?: boolean }) {
  const n = Number(value);
  if (n === 0) return null;
  return (
    <div className="flex justify-between items-start gap-3 py-2 border-b border-[var(--outline-v)] last:border-0">
      <span className="text-sm min-w-0 break-words" style={{ color: "var(--on-variant)" }}>{label}</span>
      <span className="text-sm font-semibold shrink-0 whitespace-nowrap text-right" style={{ color: "var(--error)", opacity: highlight ? 1 : 0.85, fontVariantNumeric: "tabular-nums" }}>{INR(n)}</span>
    </div>
  );
}

export default function PayslipDocument({
  slip, company, strip, netLabel = "Net Salary Credited", netSubline, className = "",
}: {
  slip: PayslipDocData;
  company: PayslipCompany | null | undefined;
  /** The label/value cells under the letterhead (e.g. Employee ID, bank details); a cell
   *  naming a payslip component is left out when that component is switched off. */
  strip: PayslipStripCell[];
  netLabel?: string;
  /** Line under the net amount label, e.g. "Paid on 30 Sept 2026 · HDFC ••••1234". */
  netSubline: string;
  className?: string;
}) {
  const gross  = Number(slip.gross_earnings  ?? 0);
  const ded    = Number(slip.total_deductions ?? 0);
  const net    = Number(slip.net_pay         ?? 0);
  const reimb  = Number(slip.reimbursements  ?? 0);
  const lopAmt = Number(slip.lop_deduction   ?? 0);
  const lopDays = Number(slip.lop_days ?? 0);
  const paWithheld = Number(slip.pa_withheld ?? 0);
  const paReleased = Number(slip.pa_released ?? 0);
  const paApplies = paWithheld > 0 || paReleased > 0;
  const finalPay = amountPayable(slip);
  // Shown only when the LOP divisor isn't the working days (the original basis).
  const excludedDays = excludedWeekdaysLabel(slip.salary_excluded_weekdays);
  const lopBasis = slip.salary_days_basis === "calendar_days" && excludedDays
    ? `${slip.salary_days} days (calendar days excl. ${excludedDays})`
    : slip.salary_days_basis === "calendar_days" ? `${slip.salary_days} calendar days`
    : slip.salary_days_basis === "fixed_30" ? "30 days"
      : slip.salary_days_basis === "scheduled_days" ? `${slip.salary_days} scheduled days` : "";
  // Additions/arrears: inside gross once it was recomputed (reimbursement /
  // bonus step), otherwise paid on top of it — shown accordingly so the
  // figures always add up to the saved net pay.
  const additions = adjustmentRows(slip, "earning");
  const additionsSeparate = additionsOutsideGross(slip);
  const additionsTotal = additions.reduce((a, r) => a + r.amount, 0);
  // Component-wise earned salary: each component as earned for the pay days.
  const earned = earnedRows(slip);
  const EARNED_LABELS: Record<string, string> = { Basic: "Basic Salary", HRA: "House Rent Allowance (HRA)" };
  const hidden = hiddenComponents(slip);
  const cells = strip.filter(c => !(c[2] && hidden.has(c[2])));
  const companyAddress = company && !hidden.has("company_address")
    ? [company.address, company.city, company.state, company.pin_code].filter(Boolean).join(", ")
    : "";

  return (
    <div className={`payslip-doc card min-w-0 ${className}`}
      style={{ boxShadow: "var(--shadow)", width: "100%", maxWidth: 820, marginInline: "auto", overflow: "hidden" }}>

      {/* Company letterhead */}
      <div className="payslip-head px-7 py-6" style={{ background: "linear-gradient(to right, var(--primary), var(--primary), var(--primary-c))" }}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            {(company?.logo_url || company?.logo) && !hidden.has("logo") && (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={company.logo_url ?? company.logo ?? ""}
                alt={company.company_name}
                style={{ maxHeight: 48, maxWidth: 160, objectFit: "contain", marginBottom: 8 }}
              />
            )}
            <div className="text-white font-bold text-lg leading-tight">
              {company?.company_name ?? "—"}
            </div>
            <div className="text-xs mt-1" style={{ color: "rgba(255,255,255,0.75)" }}>{companyAddress}</div>
            {company?.cin && !hidden.has("cin") && (
              <div className="text-[11px] mt-0.5" style={{ color: "rgba(255,255,255,0.6)" }}>CIN: {company.cin}</div>
            )}
          </div>
          <div className="text-right">
            <div className="text-white font-extrabold text-2xl tracking-wide">PAYSLIP</div>
            <div className="text-sm mt-1 font-medium" style={{ color: "rgba(255,255,255,0.75)" }}>{fmtMonth(slip.cycle_start)}</div>
            <div className="text-xs mt-0.5" style={{ color: "rgba(255,255,255,0.6)" }}>Salary Date: {fmtDate(slip.pay_date)}</div>
          </div>
        </div>
      </div>

      {/* Employee details strip */}
      <div className="payslip-detail-strip grid grid-cols-4 border-b" style={{ background: "var(--bg-low)", borderColor: "var(--outline-v)" }}>
        {cells.map(([label, value], idx) => (
          <div key={label} className="px-5 py-3 border-[var(--outline-v)]" style={{ borderLeftWidth: idx > 0 ? 1 : 0, borderLeftStyle: "solid" }}>
            <div className="text-[10px] uppercase tracking-wider mb-0.5" style={{ color: "var(--outline)" }}>{label}</div>
            <div className="text-xs font-semibold font-mono break-words" style={{ color: "var(--on-bg)" }}>{value}</div>
          </div>
        ))}
      </div>

      {/* Attendance summary */}
      {!hidden.has("attendance") && (
      <div className="flex items-center mx-6 mt-5 mb-5 rounded-xl overflow-hidden border" style={{ borderColor: "var(--outline-v)" }}>
        {[
          { label: "Working Days", value: slip.total_working_days, color: "var(--on-bg)", sub: fmtMonth(slip.cycle_start) },
          { label: "Paid Days", value: paidDays(slip), color: "var(--success)", sub: "days credited" },
          {
            label: "Loss of Pay",
            value: lopDays > 0 ? lopDays : 0,
            color: lopDays > 0 ? "var(--error)" : "var(--outline)",
            sub: lopDays > 0
              ? slip.lop_deduction_enabled === false
                ? "recorded, not deducted"
                : earned ? "earned salary for the days paid"
                : `${INR(lopAmt)} deducted${lopBasis ? ` · per day = monthly salary ÷ ${lopBasis}` : ""}`
              : "no LOP",
          },
        ].map((item, i) => (
          <div key={i} className="flex-1 text-center py-3 border-[var(--outline-v)]" style={{ background: "#fff", borderRightWidth: i < 2 ? 1 : 0, borderRightStyle: "solid" }}>
            <div className="text-2xl font-extrabold" style={{ color: item.color }}>{item.value}</div>
            <div className="text-[11px] font-medium mt-0.5" style={{ color: "var(--on-variant)" }}>{item.label}</div>
            <div className="text-[10px]" style={{ color: "var(--outline)" }}>{item.sub}</div>
          </div>
        ))}
      </div>
      )}

      {/* Earnings + Deductions */}
      <div className="payslip-earn-ded grid grid-cols-2 gap-0 mx-6 mb-5 rounded-xl overflow-hidden border" style={{ borderColor: "var(--outline-v)" }}>
        <div className="border-r" style={{ borderColor: "var(--outline-v)" }}>
          <div className="flex items-center gap-2 px-4 py-3 border-b" style={{ background: "var(--success-c)", borderColor: "var(--success-c)" }}>
            <div className="w-1 h-4 rounded-full" style={{ background: "var(--success)" }} />
            <span className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--success)" }}>Earnings</span>
          </div>
          <div className="px-4 py-2">
            {earned ? (
              <>
                {earned.map(r => <EarningRow key={r.label} label={EARNED_LABELS[r.label] ?? r.label} value={r.earned} />)}
                <EarningRow label="Bonus" value={slip.bonus} />
              </>
            ) : (
              <>
                <EarningRow label="Basic Salary"               value={slip.basic} />
                <EarningRow label="House Rent Allowance (HRA)" value={slip.hra} />
                <EarningRow label="Special Allowance"          value={slip.special_allowance} />
                <EarningRow label="Bonus"                      value={slip.bonus} />
                {Object.entries(slip.other_earnings ?? {}).map(([name, amt]) => (
                  <EarningRow key={name} label={name} value={amt} />
                ))}
              </>
            )}
            {!additionsSeparate && additions.map((r, i) => (
              <EarningRow key={`add-${i}`} label={r.label} value={r.amount} />
            ))}
          </div>
          <div className="flex justify-between items-center px-4 py-3 border-t mt-1" style={{ background: "var(--success-c)", borderColor: "var(--success-c)" }}>
            <span className="text-sm font-bold" style={{ color: "var(--success)" }}>Gross Earnings</span>
            <span className="text-base font-extrabold whitespace-nowrap" style={{ color: "var(--success)", fontVariantNumeric: "tabular-nums" }}>{INR(gross)}</span>
          </div>
        </div>

        <div>
          <div className="flex items-center gap-2 px-4 py-3 border-b" style={{ background: "var(--error-c)", borderColor: "var(--error-c)" }}>
            <div className="w-1 h-4 rounded-full" style={{ background: "var(--error)" }} />
            <span className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--error)" }}>Deductions</span>
          </div>
          <div className="px-4 py-2">
            <DeductionRow label="Provident Fund (PF)"  value={slip.pf_employee} />
            <DeductionRow label="ESI"                   value={slip.esi_employee} />
            <DeductionRow label="Professional Tax (PT)" value={slip.pt_deduction} />
            <DeductionRow label="Labour Welfare Fund"   value={slip.lwf_employee} />
            {Object.entries(slip.other_deductions ?? {}).map(([name, amt]) => (
              <DeductionRow key={name} label={name} value={amt} />
            ))}
            {adjustmentRows(slip, "deduction").map((r, i) => (
              <DeductionRow key={`adj-${i}`} label={r.label} value={r.amount} />
            ))}
            <DeductionRow label="Loss of Pay (LOP)"     value={slip.lop_deduction} highlight />
          </div>
          <div className="flex justify-between items-center px-4 py-3 border-t mt-1" style={{ background: "var(--error-c)", borderColor: "var(--error-c)" }}>
            <span className="text-sm font-bold" style={{ color: "var(--error)" }}>Total Deductions</span>
            <span className="text-base font-extrabold whitespace-nowrap" style={{ color: "var(--error)", fontVariantNumeric: "tabular-nums" }}>{INR(ded)}</span>
          </div>
        </div>
      </div>

      {/* Additions / arrears paid on top of gross — shown only then */}
      {additionsSeparate && additionsTotal > 0 && (
        <div className="mx-6 mb-5 rounded-xl border overflow-hidden" style={{ borderColor: "var(--success-c)" }}>
          <div className="flex items-center gap-2 px-4 py-3 border-b" style={{ background: "var(--success-c)", borderColor: "var(--success-c)" }}>
            <i className="ti ti-circle-plus text-sm" style={{ color: "var(--success)" }} />
            <span className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--success)" }}>Additions</span>
            <span className="ml-auto text-sm font-bold" style={{ color: "var(--success)" }}>{INR(additionsTotal)}</span>
          </div>
          <div className="px-4 py-2">
            {additions.map((r, i) => <EarningRow key={i} label={r.label} value={r.amount} />)}
          </div>
        </div>
      )}

      {/* Reimbursements — shown only if non-zero */}
      {reimb > 0 && (
        <div className="mx-6 mb-5 rounded-xl border overflow-hidden" style={{ borderColor: "var(--info-c)", background: "var(--info-c)" }}>
          <div className="flex items-center gap-2 px-4 py-3">
            <i className="ti ti-receipt text-sm" style={{ color: "var(--info)" }} />
            <span className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--info)" }}>Reimbursements</span>
            <span className="ml-auto text-sm font-bold" style={{ color: "var(--info)" }}>{INR(reimb)}</span>
          </div>
        </div>
      )}

      {/* Net salary banner */}
      <div className="payslip-net mx-6 mb-6 rounded-xl overflow-hidden" style={{ background: "var(--success)" }}>
        <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div>
            <div className="text-sm font-medium" style={{ color: "rgba(255,255,255,0.85)" }}>{netLabel}</div>
            <div className="text-white text-xs mt-1 opacity-80">{netSubline}</div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-3 text-xs" style={{ color: "rgba(255,255,255,0.75)", fontVariantNumeric: "tabular-nums" }}>
              <span>Gross {INR(gross)}</span>
              <span style={{ color: "rgba(255,255,255,0.5)" }}>−</span>
              <span>Ded. {INR(ded)}</span>
              {additionsSeparate && additionsTotal > 0 && (
                <>
                  <span style={{ color: "rgba(255,255,255,0.5)" }}>+</span>
                  <span>Add. {INR(additionsTotal)}</span>
                </>
              )}
              {reimb > 0 && (
                <>
                  <span style={{ color: "rgba(255,255,255,0.5)" }}>+</span>
                  <span>Reimb. {INR(reimb)}</span>
                </>
              )}
            </div>
          </div>
          <div className="text-right">
            <div className="font-extrabold text-white tracking-tight whitespace-nowrap" style={{ fontSize: "clamp(1.75rem, 5vw, 2.25rem)", lineHeight: 1.1, fontVariantNumeric: "tabular-nums" }}>{INR(net)}</div>
            <div className="text-xs mt-1" style={{ color: "rgba(255,255,255,0.75)" }}>{paApplies ? "Net Pay" : "In Hand"}</div>
          </div>
        </div>
        {paApplies && (
          <div className="px-6 pb-4 text-xs text-white" style={{ fontVariantNumeric: "tabular-nums" }}>
            {paWithheld > 0 && (
              <div className="flex justify-between gap-3 py-1" style={{ borderTop: "1px solid rgba(255,255,255,0.25)" }}>
                <span>Less: Performance Allowance withheld</span><span>− {INR(paWithheld)}</span>
              </div>
            )}
            {paReleased > 0 && (
              <div className="flex justify-between gap-3 py-1" style={{ borderTop: "1px solid rgba(255,255,255,0.25)" }}>
                <span>Add: Performance Allowance released</span><span>+ {INR(paReleased)}</span>
              </div>
            )}
            <div className="flex justify-between gap-3 py-1 font-extrabold text-sm" style={{ borderTop: "1px solid rgba(255,255,255,0.25)" }}>
              <span>Final Payable (In Hand)</span><span>{INR(finalPay)}</span>
            </div>
          </div>
        )}
        <div className="h-1.5 flex">
          <div style={{ background: "rgba(255,255,255,0.3)", width: `${gross + ded > 0 ? Math.round((gross / (gross + ded)) * 100) : 50}%` }} />
          <div className="flex-1" style={{ background: "var(--error)", opacity: 0.6 }} />
        </div>
      </div>

      {/* Footer */}
      {!hidden.has("footer_note") && (
        <div className="text-center text-[11px] pb-5" style={{ color: "var(--outline)" }}>
          This is a computer-generated payslip and does not require a signature.
          {company?.official_phone && (
            <> For queries contact HR at <span style={{ color: "var(--primary)" }}>{company.official_phone}</span>.</>
          )}
        </div>
      )}

      <style jsx>{`
        @media (max-width: 640px) {
          .payslip-detail-strip { grid-template-columns: 1fr 1fr; }
          .payslip-earn-ded { grid-template-columns: 1fr; }
          .payslip-earn-ded > div:first-child { border-right: 0; border-bottom: 1px solid var(--outline-v); }
          .payslip-head { padding: 18px 16px; }
        }
        @media print {
          .payslip-earn-ded { grid-template-columns: 1fr 1fr; }
          .payslip-detail-strip { grid-template-columns: repeat(4, 1fr); }
        }
      `}</style>
    </div>
  );
}
