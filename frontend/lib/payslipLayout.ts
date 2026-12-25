// Presentation of a SAVED payslip in the standard and wage-slip layouts.
// Nothing here recalculates payroll: every total shown reconciles to the
// stored figures (gross_earnings, total_deductions, net_pay).
//
// Payroll stores components at their full monthly value and LOP as one
// deduction. The wage slip instead shows each component's "Actual" (full
// month) and "Earning" (for the days paid): LOP is split across the
// components in proportion, rounded to rupees, with any rounding difference
// put on the largest component — so the Earning column always totals
// exactly the full components minus the saved LOP.
//
// Branches on component-wise earned salary save each component's earned
// amount with the payslip (earned_components) and deduct no LOP line: those
// saved amounts are shown as they are.

export interface AdjustmentItem {
  type: "addition" | "deduction" | "arrear";
  label: string;
  amount: string;
}

export interface PayslipAmounts {
  basic: string;
  hra: string;
  special_allowance: string;
  other_earnings: Record<string, number>;
  other_deductions?: Record<string, number>;
  bonus: string;
  reimbursements: string;
  gross_earnings: string;
  lop_deduction: string;
  pf_employee: string;
  esi_employee: string;
  pt_deduction: string;
  lwf_employee: string;
  adjustments_earning?: string;
  adjustments_deduction?: string;
  adjustment_items?: AdjustmentItem[];
  total_deductions: string;
  net_pay: string;
  earned_components?: SavedEarnedComponent[];
  proration_method?: string;
}

/** A component as saved with the payslip: monthly amount and earned for the pay days. */
export interface SavedEarnedComponent { name: string; role: string; monthly: string; earned: string; prorate: boolean }

export interface AmountRow { label: string; amount: number }
export interface WageSlipEarning { label: string; actual: number | null; earned: number }

const num = (v: unknown) => {
  const n = Number(v ?? 0);
  return Number.isFinite(n) ? n : 0;
};

/** Salary components that make up the processed gross (full-month values). */
export function componentRows(slip: PayslipAmounts): AmountRow[] {
  const rows: AmountRow[] = [
    { label: "Basic", amount: num(slip.basic) },
    { label: "HRA", amount: num(slip.hra) },
    { label: "Special Allowance", amount: num(slip.special_allowance) },
    ...Object.entries(slip.other_earnings ?? {}).map(([label, amount]) => ({ label, amount: num(amount) })),
  ];
  return rows.filter((r, i) => i === 0 || r.amount !== 0);
}

const ROLE_LABELS: Record<string, string> = { basic: "Basic", hra: "HRA", special_allowance: "Special Allowance" };

/** Component-wise earned salary: the saved monthly / earned amounts per component
 *  (labels as in componentRows). null when the payslip used the gross-based LOP
 *  deduction, or was computed before earned amounts were saved. */
export function earnedRows(slip: PayslipAmounts): { label: string; monthly: number; earned: number }[] | null {
  if (slip.proration_method !== "component_earned" || !slip.earned_components?.length) return null;
  return slip.earned_components.map(c => ({
    label: ROLE_LABELS[c.role] ?? c.name, monthly: num(c.monthly), earned: num(c.earned),
  }));
}

/** Split `lop` across `actuals` (rupees). Sum = round(sum(actuals) - lop), never below 0. */
export function splitLop(actuals: number[], lop: number): number[] {
  const total = actuals.reduce((a, b) => a + b, 0);
  if (total <= 0) return actuals.map(() => 0);
  const target = Math.max(0, Math.round(total - Math.max(0, lop)));
  const factor = target / total;
  const earned = actuals.map(a => Math.round(a * factor));
  const diff = target - earned.reduce((a, b) => a + b, 0);
  if (diff !== 0) {
    let largest = 0;
    actuals.forEach((a, i) => { if (a > actuals[largest]) largest = i; });
    earned[largest] += diff;
  }
  return earned;
}

/** One-time adjustments of one kind, itemised when the payslip saved the
 *  items, else (older payslips) one line for the saved total. */
export function adjustmentRows(slip: PayslipAmounts, kind: "earning" | "deduction"): AmountRow[] {
  const items = (slip.adjustment_items ?? []).filter(i =>
    kind === "deduction" ? i.type === "deduction" : i.type !== "deduction");
  if (items.length > 0) return items.map(i => ({ label: i.label, amount: num(i.amount) }));
  const total = num(kind === "deduction" ? slip.adjustments_deduction : slip.adjustments_earning);
  return total ? [{ label: kind === "deduction" ? "Other deductions" : "Additions", amount: total }] : [];
}

/** True when additions are paid on top of the saved gross (payslip as
 *  processed); false once gross was recomputed to include them (after the
 *  reimbursement / bonus step). Either way net_pay is the saved value. */
export function additionsOutsideGross(slip: PayslipAmounts): boolean {
  const additions = num(slip.adjustments_earning);
  if (!additions) return false;
  const saved = earnedRows(slip);
  const components = saved ? saved.reduce((a, r) => a + r.earned, 0)
    : componentRows(slip).reduce((a, r) => a + r.amount, 0);
  const inside = components + num(slip.bonus) + num(slip.reimbursements) + additions;
  return Math.abs(num(slip.gross_earnings) - inside) > 0.5;
}

/** Payslip components switched off for this payslip (server: payslip_hidden — the branch's
 *  setting, else the company's). Server: ecr._hidden. */
export function hiddenComponents(slip: { payslip_hidden?: string[] | null }): Set<string> {
  return new Set(slip.payslip_hidden ?? []);
}

/** Rows a layout prints as 0 that a payslip component can switch off while 0 (server: ecr._*_ZERO_ROW_KEYS). */
export const WAGE_ZERO_ROW_KEYS: Record<string, string> = { PF: "pf_row", PT: "pt_row", ESIC: "esi_row", LWF: "lwf_row" };
const TABULAR_ZERO_ROW_KEYS: Record<string, string> = {
  "Provident Fund": "pf_row", "Professional Tax": "pt_row", ESIC: "esi_row", LWF: "lwf_row", Advance: "advance_row",
};

/** Deduction rows without the switched-off ones whose amount is 0; a non-zero amount is always
 *  kept, so the payslip still adds up (server: ecr._drop_zero_rows). */
export function dropZeroRows<T extends AmountRow>(rows: T[], hidden: Set<string>, keys: Record<string, string>): T[] {
  return rows.filter(r => !(hidden.has(keys[r.label]) && !r.amount));
}

export interface WageSlipModel {
  earnings: WageSlipEarning[];
  deductions: AmountRow[];
  totals: { actual: number; earned: number; deductions: number; net: number };
}

export function wageSlipModel(slip: PayslipAmounts, fixedRows: string[] = []): WageSlipModel {
  const saved = earnedRows(slip);
  const components = saved ? saved.map(r => ({ label: r.label, amount: r.monthly })) : componentRows(slip);
  const earnedParts = saved ? saved.map(r => r.earned)
    : splitLop(components.map(r => r.amount), num(slip.lop_deduction));
  const earnings: WageSlipEarning[] = components.map((r, i) => ({
    label: r.label, actual: saved ? r.amount : Math.round(r.amount), earned: earnedParts[i],
  }));
  if (num(slip.bonus)) earnings.push({ label: "Bonus", actual: null, earned: num(slip.bonus) });
  if (num(slip.reimbursements)) earnings.push({ label: "Reimbursement", actual: null, earned: num(slip.reimbursements) });
  for (const r of adjustmentRows(slip, "earning")) earnings.push({ label: r.label, actual: null, earned: r.amount });

  const deductions: AmountRow[] = [
    { label: "PF", amount: num(slip.pf_employee) },
    { label: "PT", amount: num(slip.pt_deduction) },
    { label: "ESIC", amount: num(slip.esi_employee) },
    { label: "LWF", amount: num(slip.lwf_employee) },
    ...Object.entries(slip.other_deductions ?? {}).map(([label, amount]) => ({ label, amount: num(amount) })),
    ...adjustmentRows(slip, "deduction"),
  ];
  const present = new Set(deductions.map(d => d.label.toLowerCase()));
  for (const label of fixedRows) {
    if (!present.has(label.toLowerCase())) {
      deductions.push({ label, amount: 0 });
      present.add(label.toLowerCase());
    }
  }

  return {
    earnings,
    deductions,
    totals: {
      actual: saved ? round2(components.reduce((a, r) => a + r.amount, 0)) : Math.round(components.reduce((a, r) => a + r.amount, 0)),
      earned: round2(earnings.reduce((a, e) => a + e.earned, 0)),
      // LOP is already taken out of the Earning column, so not repeated here.
      deductions: num(slip.total_deductions) - num(slip.lop_deduction),
      net: num(slip.net_pay),
    },
  };
}

/** Payroll days saved with a payslip (server: payslip_day_breakdown) — all
 *  under the branch's Salary Days Basis when the payslip was computed. */
export interface PayslipDayBreakdown {
  salary_days_basis: string;
  /** LOP divisor: calendar days of the cycle, 30, or working days (+ not-employed days). */
  salary_days: string;
  working_days: number;
  not_employed_days: string;
  /** Salary days less days outside employment. */
  eligible_days: string;
  lop_days: string;
  lop_deducted: boolean;
  /** Eligible days less LOP (when LOP is deducted). */
  paid_days: string;
  employment_from: string | null;
  employment_to: string | null;
  /** "manual" / "import": LOP set in Payroll Days (replaces the attendance LOP); else "attendance". */
  lop_source?: "attendance" | "manual" | "import";
  /** The attendance-calculated LOP when Payroll Days replaced it. */
  attendance_lop_days?: string | null;
  lop_split: { attendance_lop_days: string | null; leave_lop_days: string | null; late_lop_days: string | null } | null;
  /** Attendance counts saved at processing; null on payslips computed before they were saved. */
  attendance: Record<"present" | "late" | "half_day" | "absent" | "weekly_off" | "holiday" | "on_leave"
    | "incomplete" | "no_record", number> & { paid_leave: string } | null;
  /** Mid-month salary revision: each revision's days and monthly salary; null / absent otherwise. */
  salary_split?: SalarySplitPart[] | null;
}

export interface SalarySplitPart {
  from: string;
  to: string;
  days: number;
  annual_ctc: string;
  monthly_ctc: string;
  monthly_gross: string;
}

interface DaysSource {
  total_working_days: number;
  lop_days: string;
  day_breakdown?: PayslipDayBreakdown | null;
}

/** Paid days under the saved basis; older API responses without the
 *  breakdown fall back to working days − LOP (their original basis). */
export function paidDays(slip: DaysSource): number {
  if (slip.day_breakdown) return num(slip.day_breakdown.paid_days);
  return Math.max(0, num(slip.total_working_days) - num(slip.lop_days));
}

/** Days the month is paid on (the LOP divisor) under the saved basis. */
export function monthDays(slip: DaysSource): number {
  return slip.day_breakdown ? num(slip.day_breakdown.salary_days) : num(slip.total_working_days);
}

const round2 = (n: number) => Math.round(n * 100) / 100;

/** Net Pay → Final Payable lines (Performance Allowance withheld / released), as the PDF prints
 *  them (ecr._pa_lines); empty when nothing was withheld or released (Net Pay is paid). */
export function paLines(slip: { net_pay: string; final_payable?: string | null; amount_payable?: string;
                                pa_withheld?: string | null; pa_released?: string | null }): [string, number][] {
  const withheld = Number(slip.pa_withheld ?? 0);
  const released = Number(slip.pa_released ?? 0);
  if (!withheld && !released) return [];
  const lines: [string, number][] = [];
  if (withheld) lines.push(["Less: Performance Allowance withheld", -withheld]);
  if (released) lines.push(["Add: Performance Allowance released", released]);
  lines.push(["FINAL PAYABLE", amountPayable(slip)]);
  return lines;
}

/** Amount paid (bank transfer): Final Payable; Net Pay on older payslips. A saved 0 stays 0. */
export function amountPayable(slip: { net_pay: string; final_payable?: string | null; amount_payable?: string }): number {
  if (slip.amount_payable !== undefined && slip.amount_payable !== null) return num(slip.amount_payable);
  return slip.final_payable === null || slip.final_payable === undefined ? num(slip.net_pay) : num(slip.final_payable);
}

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const MONTHS_LONG = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
  "OCTOBER", "NOVEMBER", "DECEMBER"];

/** "WAGES SLIP FOR THE MONTH OF SEPTEMBER-2026" for a calendar-month cycle,
 *  otherwise "WAGES SLIP FOR THE PERIOD 24 AUG-26 TO 22 SEP-26". */
export function wageSlipPeriodLabel(cycleStart: string, cycleEnd: string): string {
  const [sy, sm, sd] = cycleStart.split("-").map(Number);
  const [ey, em, ed] = cycleEnd.split("-").map(Number);
  const lastDay = new Date(Date.UTC(sy, sm, 0)).getUTCDate();
  if (sd === 1 && sy === ey && sm === em && ed === lastDay) {
    return `WAGES SLIP FOR THE MONTH OF ${MONTHS_LONG[sm - 1]}-${sy}`;
  }
  const fmt = (y: number, m: number, d: number) => `${d} ${MONTHS[m - 1]}-${String(y).slice(-2)}`;
  return `WAGES SLIP FOR THE PERIOD ${fmt(sy, sm, sd)} TO ${fmt(ey, em, ed)}`;
}

/** amount = earned for the days paid; actual = full-month amount (null for bonus / additions / PA released). */
export interface TabularEarning { label: string; actual: number | null; amount: number }

export interface TabularModel {
  earnings: TabularEarning[];
  deductions: AmountRow[];
  totals: { actual: number; earnings: number; deductions: number; net: number };
}

const TABULAR_EARNING_LABELS: Record<string, string> = { HRA: "House Rent Allowance", Bonus: "Bonus 8.33%" };

/** Tabular layout (server: ecr._tabular_model): the wage slip's earned amounts and
 *  deductions, plus Performance Allowance released (earning) / withheld (deduction),
 *  so Net Pay is the amount paid. */
export function tabularModel(
  slip: PayslipAmounts & { final_payable?: string | null; amount_payable?: string;
                           pa_withheld?: string | null; pa_released?: string | null; payslip_hidden?: string[] | null },
  fixedRows: string[] = [],
): TabularModel {
  const wage = wageSlipModel(slip, fixedRows);
  const hidden = hiddenComponents(slip);
  const earnings: TabularEarning[] = wage.earnings.map(e => ({
    label: TABULAR_EARNING_LABELS[e.label] ?? e.label, actual: e.actual, amount: e.earned,
  }));
  const released = num(slip.pa_released);
  const withheld = num(slip.pa_withheld);
  // Always an "Other Allowance" row (0 in both columns) after the salary components,
  // unless a component of that name is already listed (or the row is switched off).
  if (!hidden.has("other_allowance_row") && !earnings.some(e => e.label.toLowerCase().includes("other allowance"))) {
    let componentsEnd = 0;
    earnings.forEach((e, i) => { if (e.actual !== null) componentsEnd = i + 1; });
    earnings.splice(componentsEnd, 0, { label: "Other Allowance", actual: 0, amount: 0 });
  }
  if (released) earnings.push({ label: "Performance Allowance (Released)", actual: null, amount: released });
  const [pf, pt, esic, lwf, ...rest] = wage.deductions;
  let deductions: AmountRow[] = [
    { label: "Professional Tax", amount: pt.amount },
    { label: "Provident Fund", amount: pf.amount },
    { label: "ESIC", amount: esic.amount },             // always shown, 0 when not deducted
    { label: "LWF", amount: lwf.amount },
    ...rest,
  ];
  // Always an "Advance" row (0 when none) unless a deduction for an advance is already listed.
  if (!deductions.some(d => d.label.toLowerCase().includes("advance"))) deductions.push({ label: "Advance", amount: 0 });
  deductions = dropZeroRows(deductions, hidden, TABULAR_ZERO_ROW_KEYS);
  if (withheld) deductions.push({ label: "Performance Allowance (Withheld)", amount: withheld });
  return {
    earnings,
    deductions,
    totals: {
      actual: wage.totals.actual,
      earnings: round2(earnings.reduce((a, r) => a + r.amount, 0)),
      deductions: round2(deductions.reduce((a, r) => a + r.amount, 0)),
      net: amountPayable(slip),
    },
  };
}

const MONTHS_TITLE = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "Payslip For the Month of Nov - 2026" — the salary month is the cycle's end month. */
export function tabularTitle(cycleEnd: string): string {
  const [y, m] = cycleEnd.split("-").map(Number);
  return `Payslip For the Month of ${MONTHS_TITLE[m - 1]} - ${y}`;
}

const ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
  "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"];
const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

function wordsBelow1000(n: number): string {
  const parts: string[] = [];
  if (n >= 100) { parts.push(`${ONES[Math.floor(n / 100)]} Hundred`); n %= 100; }
  if (n >= 20) parts.push(TENS[Math.floor(n / 10)] + (n % 10 ? ` ${ONES[n % 10]}` : ""));
  else if (n) parts.push(ONES[n]);
  return parts.join(" ");
}

function indianWords(n: number): string {
  const parts: string[] = [];
  for (const [size, name] of [[1e7, "Crore"], [1e5, "Lakh"], [1000, "Thousand"]] as const) {
    if (n >= size) {
      const q = Math.floor(n / size);
      parts.push(`${size === 1e7 ? indianWords(q) : wordsBelow1000(q)} ${name}`);
      n %= size;
    }
  }
  if (n) parts.push(wordsBelow1000(n));
  return parts.join(" ");
}

/** Indian numbering: 14181 → "Rupees Fourteen Thousand One Hundred Eighty One Only"; paise when
 *  present ("… and Fifty Paise Only"). Server: ecr.amount_in_words. */
export function amountInWords(amount: number): string {
  const total = Math.round(Math.abs(amount) * 100);
  const rupees = Math.floor(total / 100);
  const paise = total % 100;
  return `Rupees ${indianWords(rupees) || "Zero"}${paise ? ` and ${wordsBelow1000(paise)} Paise` : ""} Only`;
}
