import { describe, expect, it } from "vitest";
import {
  WAGE_ZERO_ROW_KEYS, additionsOutsideGross, adjustmentRows, amountPayable, componentRows, dropZeroRows, earnedRows, hiddenComponents,
  monthDays, paidDays, paLines, splitLop, tabularModel,
  tabularTitle, wageSlipModel, wageSlipPeriodLabel, amountInWords, type PayslipAmounts, type PayslipDayBreakdown,
} from "./payslipLayout";
import { samplePayslip } from "@/app/dashboard/settings/payroll-config/_components/PayslipLayoutPreview";

const base: PayslipAmounts = {
  basic: "20000.00", hra: "10000.00", special_allowance: "5000.00", other_earnings: {},
  other_deductions: {}, bonus: "0.00", reimbursements: "0.00", gross_earnings: "35000.00",
  lop_deduction: "1346.15", pf_employee: "1800.00", esi_employee: "0.00", pt_deduction: "200.00",
  lwf_employee: "10.00", adjustments_earning: "0.00", adjustments_deduction: "0.00", adjustment_items: [],
  total_deductions: "3356.15", net_pay: "31643.85",
};

describe("splitLop", () => {
  it("totals exactly the full amount minus LOP, rounded", () => {
    const earned = splitLop([20000, 10000, 5000], 1346.15);
    expect(earned.reduce((a, b) => a + b, 0)).toBe(Math.round(35000 - 1346.15));
  });
  it("no LOP keeps the actual amounts", () => {
    expect(splitLop([13325, 899, 1110], 0)).toEqual([13325, 899, 1110]);
  });
  it("never goes below zero", () => {
    expect(splitLop([100, 50], 500)).toEqual([0, 0]);
  });
});

describe("wageSlipModel", () => {
  it("reconciles to the saved net pay", () => {
    const m = wageSlipModel(base, ["Food", "PF"]);
    expect(m.totals.actual).toBe(35000);
    expect(m.totals.earned).toBe(33654);
    expect(m.totals.deductions).toBeCloseTo(2010, 2);
    expect(m.totals.net).toBeCloseTo(31643.85, 2);
    // Earning − deductions shown = net (within the LOP rounding, under ₹1).
    expect(Math.abs(m.totals.earned - m.totals.deductions - m.totals.net)).toBeLessThan(1);
    // Fixed rows added once, as 0; PF not duplicated.
    expect(m.deductions.map(d => d.label)).toEqual(["PF", "PT", "ESIC", "LWF", "Food"]);
  });

  it("lists itemised adjustments and other components", () => {
    const m = wageSlipModel({
      ...base, lop_deduction: "0", other_earnings: { "Interim Bonus": 1110 }, gross_earnings: "36110.00",
      adjustments_earning: "500.00", adjustments_deduction: "150.00",
      adjustment_items: [
        { type: "arrear", label: "Arrear", amount: "500.00" },
        { type: "deduction", label: "Shoes", amount: "150.00" },
      ],
    });
    expect(m.earnings.map(e => e.label)).toEqual(["Basic", "HRA", "Special Allowance", "Interim Bonus", "Arrear"]);
    expect(m.earnings[4]).toEqual({ label: "Arrear", actual: null, earned: 500 });
    expect(m.deductions.at(-1)).toEqual({ label: "Shoes", amount: 150 });
  });
});

describe("adjustments", () => {
  it("older payslips without items show the saved totals", () => {
    const slip = { ...base, adjustments_deduction: "75.00", adjustments_earning: "200.00" };
    expect(adjustmentRows(slip, "deduction")).toEqual([{ label: "Other deductions", amount: 75 }]);
    expect(adjustmentRows(slip, "earning")).toEqual([{ label: "Additions", amount: 200 }]);
  });
  it("detects whether additions are already inside gross", () => {
    expect(additionsOutsideGross({ ...base, adjustments_earning: "500.00" })).toBe(true);
    expect(additionsOutsideGross({ ...base, adjustments_earning: "500.00", gross_earnings: "35500.00" })).toBe(false);
    expect(additionsOutsideGross(base)).toBe(false);
  });
  it("hides zero components except Basic", () => {
    expect(componentRows({ ...base, basic: "0", special_allowance: "0" }).map(r => r.label)).toEqual(["Basic", "HRA"]);
  });
});

describe("wageSlipPeriodLabel", () => {
  it("calendar month", () => {
    expect(wageSlipPeriodLabel("2026-09-01", "2026-09-30")).toBe("WAGES SLIP FOR THE MONTH OF SEPTEMBER-2026");
    expect(wageSlipPeriodLabel("2026-02-01", "2026-02-28")).toBe("WAGES SLIP FOR THE MONTH OF FEBRUARY-2026");
  });
  it("custom period", () => {
    expect(wageSlipPeriodLabel("2026-08-24", "2026-09-22")).toBe("WAGES SLIP FOR THE PERIOD 24 AUG-26 TO 22 SEP-26");
  });
});

describe("payroll days follow the saved Salary Days Basis", () => {
  const breakdown = (over: Partial<PayslipDayBreakdown>): PayslipDayBreakdown => ({
    salary_days_basis: "calendar_days", salary_days: "30", working_days: 18, not_employed_days: "10",
    eligible_days: "20", lop_days: "2", lop_deducted: true, paid_days: "18", employment_from: "2026-11-11",
    employment_to: "2026-11-30", lop_split: null, attendance: null, ...over,
  });
  it("calendar basis: month days are the cycle days and paid days exclude not-employed days and LOP", () => {
    const slip = { total_working_days: 18, lop_days: "2", day_breakdown: breakdown({}) };
    expect(monthDays(slip)).toBe(30);
    expect(paidDays(slip)).toBe(18);
  });
  it("fixed 30 basis", () => {
    const slip = { total_working_days: 26, lop_days: "1", day_breakdown: breakdown({
      salary_days_basis: "fixed_30", salary_days: "30", not_employed_days: "0", eligible_days: "30", paid_days: "29" }) };
    expect([monthDays(slip), paidDays(slip)]).toEqual([30, 29]);
  });
  it("older responses without the breakdown keep working days minus LOP", () => {
    expect(paidDays({ total_working_days: 25, lop_days: "1.5" })).toBe(23.5);
    expect(monthDays({ total_working_days: 25, lop_days: "1.5" })).toBe(25);
  });
});

// Phase 2 — component-wise earned salary (invented figures).
describe("component-wise earned salary", () => {
  const earnedSlip: PayslipAmounts = {
    ...base, basic: "15000.00", hra: "9000.00", special_allowance: "0.00",
    other_earnings: { Bonus: 1250, "Other Allowance": 4750 }, lop_deduction: "0.00",
    gross_earnings: "29350.00", pf_employee: "0.00", lwf_employee: "0.00", total_deductions: "200.00",
    adjustments_earning: "350.00", adjustment_items: [{ type: "addition", label: "Extra Work Pay", amount: "350.00" }],
    net_pay: "29150.00", proration_method: "component_earned",
    earned_components: [
      { name: "Basic", role: "basic", monthly: "15000.00", earned: "14500.00", prorate: true },
      { name: "HRA", role: "hra", monthly: "9000.00", earned: "8700.00", prorate: true },
      { name: "Bonus", role: "other", monthly: "1250.00", earned: "1208.00", prorate: true },
      { name: "Other Allowance", role: "other", monthly: "4750.00", earned: "4592.00", prorate: true },
    ],
  };

  it("earnedRows uses the saved amounts only for component-wise payslips", () => {
    expect(earnedRows(earnedSlip)?.map(r => [r.label, r.earned])).toEqual(
      [["Basic", 14500], ["HRA", 8700], ["Bonus", 1208], ["Other Allowance", 4592]]);
    expect(earnedRows({ ...earnedSlip, proration_method: "gross_lop" })).toBeNull();
    expect(earnedRows({ ...earnedSlip, earned_components: [] })).toBeNull();
  });

  it("wage slip shows monthly as Actual and the saved earned amounts, reconciling to net", () => {
    const m = wageSlipModel(earnedSlip);
    expect(m.earnings.slice(0, 4).map(e => [e.label, e.actual, e.earned])).toEqual(
      [["Basic", 15000, 14500], ["HRA", 9000, 8700], ["Bonus", 1250, 1208], ["Other Allowance", 4750, 4592]]);
    expect(m.totals.actual).toBe(30000);
    expect(m.totals.earned).toBe(29350);                       // earned 29,000 + addition 350 = saved gross
    expect(m.totals.earned - m.totals.deductions).toBe(m.totals.net);
  });

  it("additions are inside the saved gross", () => {
    expect(additionsOutsideGross(earnedSlip)).toBe(false);
  });

  it("amountPayable: Final Payable, Net Pay for older payslips, and a saved 0 stays 0", () => {
    expect(amountPayable({ net_pay: "100.00", amount_payable: "80.00" })).toBe(80);
    expect(amountPayable({ net_pay: "100.00", final_payable: null })).toBe(100);
    expect(amountPayable({ net_pay: "100.00" })).toBe(100);
    expect(amountPayable({ net_pay: "100.00", final_payable: "0.00" })).toBe(0);
  });

  it("paLines: PA withheld / released and Final Payable, as the PDF wage slip prints them", () => {
    expect(paLines({ net_pay: "17034.00", pa_withheld: "2853.00", pa_released: "0.00", amount_payable: "14181.00" }))
      .toEqual([["Less: Performance Allowance withheld", -2853], ["FINAL PAYABLE", 14181]]);
    expect(paLines({ net_pay: "17034.00", pa_withheld: "0.00", pa_released: "1000.00", amount_payable: "18034.00" }))
      .toEqual([["Add: Performance Allowance released", 1000], ["FINAL PAYABLE", 18034]]);
    expect(paLines({ net_pay: "26150.00", pa_withheld: null, pa_released: null })).toEqual([]);   // nothing held: Net Pay is paid
  });
});

describe("tabularModel", () => {
  it("earned amounts and deductions reconcile to the net pay; PT first, ESIC only when deducted", () => {
    const m = tabularModel(base);
    expect(m.earnings.map(e => e.label)).toEqual(["Basic", "House Rent Allowance", "Special Allowance", "Other Allowance"]);
    expect(m.deductions.map(d => d.label)).toEqual(["Professional Tax", "Provident Fund", "ESIC", "LWF", "Advance"]);
    // Actual = full-month amounts; Amount = earned after LOP
    expect(m.earnings.map(e => e.actual)).toEqual([20000, 10000, 5000, 0]);
    expect(m.totals.actual).toBe(35000);
    expect(m.totals.earnings).toBe(Math.round(35000 - 1346.15));
    expect(m.totals.net).toBe(31643.85);
    expect(m.totals.earnings - m.totals.deductions).toBeCloseTo(m.totals.net, 0);
  });
  it("Performance Allowance withheld is a deduction and Net Pay is the amount paid", () => {
    const m = tabularModel({ ...base, pa_withheld: "1000.00", final_payable: "30643.85" });
    expect(m.deductions.at(-1)).toEqual({ label: "Performance Allowance (Withheld)", amount: 1000 });
    expect(m.totals.net).toBe(30643.85);
    expect(m.totals.earnings - m.totals.deductions).toBeCloseTo(m.totals.net, 0);
  });
  it("Performance Allowance released is an earning", () => {
    const m = tabularModel({ ...base, pa_released: "500.00", final_payable: "32143.85" });
    expect(m.earnings.at(-1)).toEqual({ label: "Performance Allowance (Released)", actual: null, amount: 500 });
    expect(m.totals.earnings - m.totals.deductions).toBeCloseTo(m.totals.net, 0);
  });
  it("title uses the cycle's end month", () => {
    expect(tabularTitle("2026-11-30")).toBe("Payslip For the Month of Nov - 2026");
  });
});

describe("payslip layout preview sample", () => {
  const opts = { uan: "masked" as const, esic: "hidden" as const, fixedRows: ["Food"], contactEmail: " hr@example.com ",
                 contactPhone: "", stampUrl: null };
  it("is last month's payslip whose layouts reconcile to the amount paid", () => {
    const s = samplePayslip(opts, new Date(2026, 11, 24));
    expect([s.cycle_start, s.cycle_end]).toEqual(["2026-11-01", "2026-11-30"]);
    const t = tabularModel(s, s.fixed_deduction_rows);
    expect(t.totals.net).toBe(Number(s.final_payable));
    expect(t.totals.earnings - t.totals.deductions).toBeCloseTo(t.totals.net, 2);
    expect(wageSlipModel(s, s.fixed_deduction_rows).totals.net).toBe(Number(s.net_pay));
  });
  it("applies the page's UAN / ESIC display and contact line", () => {
    const s = samplePayslip(opts);
    expect(s.uan_display).toBe("********0400");
    expect(s.esic_display).toBeNull();
    expect(s.payslip_contact).toEqual({ email: "hr@example.com", phone: "" });
    expect(samplePayslip({ ...opts, uan: "full" }).uan_display).toBe("100200300400");
  });
});

describe("tabular payslip: Advance row and net pay in words", () => {
  it("shows Advance as 0, or the advance deduction itself without a duplicate row", () => {
    expect(tabularModel(base).deductions.find(d => d.label === "Advance")).toEqual({ label: "Advance", amount: 0 });
    const withAdvance = tabularModel({
      ...base, adjustments_deduction: "2000.00", total_deductions: "5356.15", net_pay: "29643.85",
      adjustment_items: [{ type: "deduction", label: "Salary Advance", amount: "2000.00" }],
    });
    expect(withAdvance.deductions.filter(d => d.label.toLowerCase().includes("advance")))
      .toEqual([{ label: "Salary Advance", amount: 2000 }]);
    expect(withAdvance.totals.earnings - withAdvance.totals.deductions).toBeCloseTo(withAdvance.totals.net, 0);
  });
  it("writes amounts in Indian numbering, with paise", () => {
    expect(amountInWords(14181)).toBe("Rupees Fourteen Thousand One Hundred Eighty One Only");
    expect(amountInWords(707907)).toBe("Rupees Seven Lakh Seven Thousand Nine Hundred Seven Only");
    expect(amountInWords(1234567.5)).toBe("Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Fifty Paise Only");
    expect(amountInWords(10000000)).toBe("Rupees One Crore Only");
    expect(amountInWords(0)).toBe("Rupees Zero Only");
  });
});

describe("tabular payslip: ESIC, Other Allowance and Bonus 8.33%", () => {
  it("always lists ESIC (0 when not deducted) and Other Allowance (0 / 0) after the components", () => {
    const m = tabularModel(base);
    expect(m.deductions.find(d => d.label === "ESIC")).toEqual({ label: "ESIC", amount: 0 });
    expect(m.earnings[3]).toEqual({ label: "Other Allowance", actual: 0, amount: 0 });
  });
  it("shows an Other Allowance component once, with its amounts, and Bonus as 'Bonus 8.33%'", () => {
    const m = tabularModel({ ...base, bonus: "1100.00", other_earnings: { "Other Allowance": 2000 },
                             gross_earnings: "38100.00", net_pay: "34743.85" });
    expect(m.earnings.filter(e => e.label.toLowerCase().includes("other allowance")).map(e => e.actual)).toEqual([2000]);
    expect(m.earnings.at(-1)).toEqual({ label: "Bonus 8.33%", actual: null, amount: 1100 });
  });
});

describe("payslip components switched off (same rules as the PDF)", () => {
  const ZERO_ROWS = ["pf_row", "esi_row", "pt_row", "lwf_row", "advance_row", "other_allowance_row"];

  it("hides 0 rows but always keeps an amount, so the totals still reconcile", () => {
    const shown = tabularModel(base);
    const m = tabularModel({ ...base, payslip_hidden: ZERO_ROWS });
    // PF 1800, PT 200 and LWF 10 have amounts and stay; ESIC and Advance are 0 and go.
    expect(m.deductions.map(d => d.label)).toEqual(["Professional Tax", "Provident Fund", "LWF"]);
    expect(m.earnings.some(e => e.label === "Other Allowance")).toBe(false);
    expect(m.totals).toEqual(shown.totals);                       // amounts and totals never change
  });

  it("keeps a non-zero Advance and the withheld Performance Allowance", () => {
    const m = tabularModel({ ...base, payslip_hidden: ZERO_ROWS, adjustments_deduction: "500.00",
      adjustment_items: [{ label: "Salary Advance", type: "deduction", amount: "500.00" }],
      pa_withheld: "1000.00", final_payable: "31490.00" });
    expect(m.deductions.map(d => d.label)).toContain("Salary Advance");
    expect(m.deductions.at(-1)).toEqual({ label: "Performance Allowance (Withheld)", amount: 1000 });
  });

  it("wage slip: only 0 statutory rows are dropped", () => {
    const rows = wageSlipModel({ ...base, pf_employee: "0.00" }).deductions;
    const kept = dropZeroRows(rows, hiddenComponents({ payslip_hidden: ["pf_row", "esi_row", "lwf_row"] }), WAGE_ZERO_ROW_KEYS);
    expect(kept.map(d => d.label)).toEqual(["PT", "LWF"]);       // LWF has 10, so it stays
    expect(dropZeroRows(rows, hiddenComponents({}), WAGE_ZERO_ROW_KEYS)).toEqual(rows);
  });
});
