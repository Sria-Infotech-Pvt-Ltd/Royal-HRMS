"use client";

// Payslip components checklist — used for the company default (Payslip tab) and a branch's
// own setting (Branch Config). The list comes from the server (payslip_component_catalog),
// so a new component appears here without a screen change. Presentation only: amounts,
// totals and payroll records never change, and a non-zero amount is always printed.

import type { PayslipComponentInfo, PayslipTemplate } from "@/types/payroll";

const LAYOUT_NAMES: Record<PayslipTemplate, string> = { standard: "Standard", wage_slip: "Wage slip", tabular: "Tabular" };

export default function PayslipComponentsPicker({ catalog, hidden, onChange, disabled = false, exclude = [] }: {
  catalog: PayslipComponentInfo[];
  /** Keys switched off. */
  hidden: string[];
  onChange: (hidden: string[]) => void;
  disabled?: boolean;
  /** Keys controlled elsewhere on the page (left out of this list). */
  exclude?: string[];
}) {
  const items = catalog.filter(c => !exclude.includes(c.key));
  const groups = [...new Set(items.map(c => c.group))];
  const off = new Set(hidden);

  function toggle(key: string, show: boolean) {
    const next = new Set(off);
    if (show) next.delete(key); else next.add(key);
    // Keep the server's order so an unchanged list compares equal.
    onChange(catalog.map(c => c.key).filter(k => next.has(k)));
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
        {groups.map(group => (
          <div key={group} className="rounded-xl border p-3" style={{ borderColor: "var(--outline-v)", background: "var(--bg-low)" }}>
            <div className="text-[12px] font-semibold mb-2" style={{ color: "var(--on-bg)" }}>{group}</div>
            <div className="flex flex-col gap-1.5">
              {items.filter(c => c.group === group).map(c => (
                <label key={c.key} className="flex items-start gap-2 text-[13px]"
                  style={{ color: "var(--on-bg)", cursor: disabled ? "default" : "pointer" }}>
                  <input type="checkbox" checked={!off.has(c.key)} disabled={disabled} style={{ marginTop: 3 }}
                    onChange={e => toggle(c.key, e.target.checked)} />
                  <span>
                    {c.label}
                    <span className="block text-[11px]" style={{ color: "var(--outline)" }}>
                      {c.layouts.map(l => LAYOUT_NAMES[l] ?? l).join(" · ")}
                    </span>
                  </span>
                </label>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="text-[11px]" style={{ color: "var(--outline)" }}>
        Ticked = printed. Rows under &ldquo;when 0&rdquo; are hidden only while their amount is 0 — an amount is always printed,
        so the payslip still adds up. Always printed: employee name and ID, pay period, earnings and deductions with an
        amount, Performance Allowance when withheld or released, the totals and Net Pay. Applies straight away to payslips
        on screen and to draft PDFs; a published payslip&apos;s PDF stays exactly as issued.
      </div>
    </div>
  );
}
