import { describe, expect, it } from "vitest";
import type { CycleCalculationIssues } from "@/types/payrollCtc";
import { toValidationItems } from "./ValidationStep";

function report(overrides: Partial<CycleCalculationIssues> = {}): CycleCalculationIssues {
  return { payslip_count: 2, blocking_count: 0, outdated_count: 0, issues: [], ...overrides };
}

describe("payroll validation (server report)", () => {
  it("lists nothing when the server found no problem", () => {
    expect(toValidationItems(report())).toEqual([]);
  });

  it("reports a cycle without payslips as an error", () => {
    const items = toValidationItems(report({ payslip_count: 0 }));
    expect(items.map(item => [item.id, item.severity])).toEqual([["no-payslips", "error"]]);
  });

  it("keeps the server's errors and warnings, naming who, and leaves information notes on the payslips", () => {
    const items = toValidationItems(report({
      blocking_count: 1,
      issues: [
        { code: "outdated", severity: "error", message: "Recompute payroll.", employees: ["Asha"] },
        { code: "esi_switched_off", severity: "warning", message: "ESI is off.", employees: ["Ravi"] },
        { code: "pf_zero_excluded", severity: "info", message: "Excluded employee.", employees: ["Ravi"] },
      ],
    }));
    expect(items.map(item => [item.id, item.severity, item.employees])).toEqual([
      ["error:outdated", "error", ["Asha"]],
      ["warning:esi_switched_off", "warn", ["Ravi"]],
    ]);
    expect(items[0].message).toBe("Recompute payroll.");
  });
});
