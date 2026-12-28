"use client";

// Tabular payslip layout (Payroll Settings → Payslip → Layout "Tabular"):
// logo and company name, Head Office address, the contact line (Payslip
// settings) centred, employee details table, Earnings | Deductions table,
// Net Pay / Mode of Payment / Total Net Payable. Renders the SAVED payslip
// only (lib/payslipLayout tabularModel): nothing is recalculated. Same layout
// as the PDF (server: ecr._tabular_story).

import type { PayslipCompanyHeader } from "@/types/payroll";
import type { PayslipCompany } from "@/components/payroll/PayslipDocument";
import { amountInWords, hiddenComponents, paidDays, tabularModel, tabularTitle, type PayslipAmounts, type PayslipDayBreakdown } from "@/lib/payslipLayout";

export interface TabularSlipData extends PayslipAmounts {
  cycle_end: string;
  employee_name: string;
  employee_id_code: string;
  department: string;
  designation: string;
  branch: string;
  total_working_days: number;
  lop_days: string;
  day_breakdown?: PayslipDayBreakdown | null;
  company_header: PayslipCompanyHeader | null;
  uan_display: string | null;
  esic_display: string | null;
  fixed_deduction_rows: string[];
  pan_number?: string | null;
  /** Bank account number, masked by the server (last 4 digits). */
  account_number_display?: string | null;
  bank_name?: string | null;
  date_of_joining?: string | null;
  payslip_contact?: { email: string; phone: string } | null;
  /** Payslip components switched off (server-resolved: branch setting, else company). */
  payslip_hidden?: string[] | null;
  pa_withheld?: string | null;
  pa_released?: string | null;
  final_payable?: string | null;
  amount_payable?: string;
}

const amt = (n: number) => n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
const amt2 = (n: number) => n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const days = (n: number) => (n % 1 ? n.toFixed(1) : String(n));

/** "2026-02-02" → "02-02-26", as on the client's payslip. */
function dmy(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}-${m}-${y.slice(-2)}`;
}

export default function TabularPayslipDocument({ slip, company }: {
  slip: TabularSlipData;
  /** Live company record — logo only; name/address come from the payslip's saved header when present. */
  company: PayslipCompany | null | undefined;
}) {
  const hidden = hiddenComponents(slip);
  const header = slip.company_header ?? company;
  const address = header && !hidden.has("company_address")
    ? [header.address, header.city, header.state, header.pin_code].filter(Boolean).join(", ") : "";
  const logo = hidden.has("logo") ? null : (company?.logo_url ?? company?.logo ?? null);
  const contact = hidden.has("contact_line") ? null : slip.payslip_contact;
  const model = tabularModel(slip, hidden.has("fixed_deduction_rows") ? [] : (slip.fixed_deduction_rows ?? []));
  const lopDays = Number(slip.lop_days ?? 0);

  // [label, value, component that switches the row off]
  const visible = (rows: [string, string, string | null][]): [string, string][] =>
    rows.filter(([, , key]) => !key || !hidden.has(key)).map(([label, value]) => [label, value]);
  const left = visible([
    ["Employee Id", slip.employee_id_code || "—", null],
    ["Designation", slip.designation || "—", "designation"],
    ["Date Of Joining", dmy(slip.date_of_joining), "date_of_joining"],
    ["PAN", slip.pan_number || "—", "pan"],
    ["Department", slip.department || "—", "department"],
  ]);
  const right = visible([
    ["Location", slip.branch || "—", "branch"],
    ["LOP Days", days(lopDays), "attendance"],
    ["Worked Days", days(paidDays(slip)), "attendance"],
    // UAN / ESIC as set in Payslip settings, account number masked; "—" when not available.
    ["UAN", slip.uan_display || "—", "uan"],
    ["ESIC No.", slip.esic_display || "—", "esic_number"],
    ["Bank Name", slip.bank_name || "—", "bank_account"],
    ["Account No.", slip.account_number_display || "—", "bank_account"],
  ]);
  const infoRows = Math.max(left.length, right.length);
  const gridRows = Math.max(model.earnings.length, model.deductions.length);

  return (
    <div className="tp-doc payslip-doc">
      <div className="tp-head">
        {/* Logo | name | empty column of the logo's width, so the name is centred on the page. */}
        <div className="tp-brand">
          <div>
            {logo && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={logo} alt="Company logo" className="tp-logo" />
            )}
          </div>
          <div className="tp-company">{header?.company_name ?? "—"}</div>
          <div />
        </div>
        {address && <div className="tp-center"><b><u>Head Office:</u></b> {address}</div>}
        {contact && (contact.email || contact.phone) && (
          <div className="tp-center tp-contact">
            {contact.email && <span>Email id- {contact.email}</span>}
            {contact.phone && <span>Contact No- {contact.phone}</span>}
          </div>
        )}
      </div>
      <div className="tp-title">{tabularTitle(slip.cycle_end)}</div>

      <table className="tp-table">
        <tbody>
          <tr>
            <th>Employee Name :</th>
            <th colSpan={3}>{slip.employee_name || "—"}</th>
          </tr>
          {Array.from({ length: infoRows }, (_, i) => (
            <tr key={i}>
              <td>{left[i]?.[0] ?? ""}</td><td>{left[i]?.[1] ?? ""}</td>
              <td>{right[i]?.[0] ?? ""}</td><td className="tp-c">{right[i]?.[1] ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <table className="tp-table tp-grid">
        <thead>
          <tr>
            <th>Salary Head</th><th className="tp-num">Actual (Rs)</th><th className="tp-num">Amount (Rs)</th>
            <th>Deductions</th><th className="tp-num">Amount (Rs)</th>
          </tr>
        </thead>
        <tbody>
          {Array.from({ length: gridRows }, (_, i) => {
            const e = model.earnings[i];
            const d = model.deductions[i];
            return (
              <tr key={i}>
                <td>{e?.label ?? ""}</td>
                <td className="tp-num">{e && e.actual !== null ? amt(e.actual) : ""}</td>
                <td className="tp-num tp-sep">{e ? amt(e.amount) : ""}</td>
                <td>{d?.label ?? ""}</td>
                <td className="tp-num">{d ? amt(d.amount) : ""}</td>
              </tr>
            );
          })}
          <tr className="tp-total">
            <td>Total Earnings</td>
            <td className="tp-num">{amt2(model.totals.actual)}</td>
            <td className="tp-num tp-sep">{amt2(model.totals.earnings)}</td>
            <td>Total Deductions</td>
            <td className="tp-num">{amt2(model.totals.deductions)}</td>
          </tr>
        </tbody>
      </table>

      <table className="tp-table tp-foot">
        <tbody>
          <tr><th>Net Pay:</th><th>{amt2(model.totals.net)}</th></tr>
          {!hidden.has("net_pay_words") && <tr><th>Net Pay (In Words):</th><th>{amountInWords(model.totals.net)}</th></tr>}
          {!hidden.has("mode_of_payment") && <tr><th>Mode Of Payment:</th><th>Bank Transfer</th></tr>}
          <tr><th>Total Net Payable:</th><th>{amt2(model.totals.net)}</th></tr>
          {!hidden.has("footer_note") && (
            <tr><td colSpan={2}>This is system generated payslip and does not require authentication</td></tr>
          )}
        </tbody>
      </table>

      <style jsx>{`
        .tp-doc { background: #fff; color: #111; width: 100%; max-width: 820px; margin-inline: auto;
          border: 1px solid #555; font-size: 12.5px; }
        .tp-head { padding: 10px 12px 6px; }
        .tp-brand { display: grid; grid-template-columns: 130px 1fr 130px; align-items: center; gap: 8px; }
        .tp-logo { display: block; max-height: 120px; max-width: 130px; object-fit: contain; }
        .tp-company { text-align: center; font-size: 16px; font-weight: 700; letter-spacing: .2px; }
        .tp-center { text-align: center; margin-top: 6px; }
        .tp-contact { display: flex; justify-content: center; flex-wrap: wrap; gap: 6px 28px; font-weight: 700; }
        .tp-title { background: #ffc000; text-align: center; font-weight: 700; padding: 4px; border-top: 1px solid #555;
          border-bottom: 1px solid #555; }
        .tp-table { width: 100%; border-collapse: collapse; }
        .tp-table th, .tp-table td { border: 1px solid #999; padding: 4px 8px; text-align: left; vertical-align: middle; }
        .tp-table th { font-weight: 700; }
        .tp-c { text-align: center !important; }
        .tp-grid { margin-top: 12px; border: 1px solid #555; }
        .tp-grid thead th { background: #ffc000; border-color: #555; }
        .tp-grid tbody td { border-top: none; border-bottom: none; }
        .tp-sep { border-right: 1px solid #555 !important; }
        .tp-total td { font-weight: 700; border-top: 1px solid #555 !important; }
        .tp-num { text-align: right !important; font-variant-numeric: tabular-nums; white-space: nowrap; }
        .tp-foot { border: 1px solid #555; border-top: none; }
        .tp-foot th:first-child { width: 24%; }
        .tp-foot td { font-size: 11.5px; font-weight: 700; }
        @media (max-width: 640px) {
          .tp-doc { font-size: 11px; }
          .tp-brand { grid-template-columns: 90px 1fr 90px; }
          .tp-logo { max-height: 70px; max-width: 90px; }
          .tp-company { font-size: 14px; }
          .tp-table th, .tp-table td { padding: 2px 4px; }
        }
      `}</style>
    </div>
  );
}
