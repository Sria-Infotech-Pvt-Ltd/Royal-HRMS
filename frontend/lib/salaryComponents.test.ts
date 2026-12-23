import { describe, expect, it } from "vitest";
import { blankComponent, compareRows, messageArea, quickCheck, toInputs } from "./salaryComponents";
import { acknowledgementLabel, excludedWeekdaysLabel, payrollPeriodsLabel, queryWindowHours, salaryMonthLabel, type SalaryComponentInput, type SalaryPreviewRow } from "@/types/payroll";

const row = (over: Partial<SalaryComponentInput> = {}): SalaryComponentInput => ({
  source_component: "tmpl-1", name: "Basic", component_type: "earning", calculation_type: "percentage_of_ctc",
  role: "basic", value: "40", order: 1, is_taxable: true, is_enabled: true, ...over,
});
const preview = (name: string, monthly: string, over: Partial<SalaryPreviewRow> = {}): SalaryPreviewRow => ({
  ...row({ name, role: "other" }), monthly_amount: monthly, annual_amount: String(Number(monthly) * 12), ...over,
});

describe("salary component helpers", () => {
  it("strips preview-only amounts before sending rows back", () => {
    const [r] = toInputs([preview("Basic", "20000.00")]);
    expect(r).not.toHaveProperty("monthly_amount");
    expect(r).not.toHaveProperty("annual_amount");
    expect(r.name).toBe("Basic");
  });

  it("saved revision rows (Update CTC prefill) keep their values and drop the id and amounts", () => {
    const saved = { ...preview("HRA", "1167.00", { calculation_type: "fixed", value: "1167.0000", role: "hra" }), id: "c1" };
    const [r] = toInputs([saved]);
    expect(r).not.toHaveProperty("id");
    expect(r).not.toHaveProperty("monthly_amount");
    expect(r).toMatchObject({ name: "HRA", calculation_type: "fixed", value: "1167.0000", role: "hra" });
  });

  it("new rows are employee-only (no template link) and enabled", () => {
    expect(blankComponent(5)).toMatchObject({ source_component: null, order: 5, is_enabled: true, role: "other" });
  });

  it("flags blank names, duplicates (any case), bad numbers and repeated Basic", () => {
    expect(quickCheck([row()])).toEqual([]);
    expect(quickCheck([row({ name: " " })])).toEqual(["Row 1: name is required."]);
    expect(quickCheck([row(), row({ name: "BASIC", role: "other" })])).toContain('"BASIC" appears more than once.');
    expect(quickCheck([row({ value: "abc" })])).toContain("Basic: value must be a number.");
    expect(quickCheck([row({ value: "-1" })])).toContain("Basic: value cannot be negative.");
    expect(quickCheck([row(), row({ name: "Basic 2" })])).toContain("Only one enabled component can be Basic.");
    expect(quickCheck([row(), row({ name: "Basic 2", is_enabled: false })])).toEqual([]);
  });

  it("compares current and proposed monthly amounts by component", () => {
    const out = compareRows(
      [preview("Basic", "20000"), preview("HRA", "10000")],
      [preview("Basic", "24000"), preview("Conveyance", "1600"), preview("HRA", "0", { is_enabled: false })],
    );
    expect(out).toEqual([
      { name: "Basic", previous: 20000, proposed: 24000, change: 4000 },
      { name: "HRA", previous: 10000, proposed: null, change: -10000 },
      { name: "Conveyance", previous: null, proposed: 1600, change: 1600 },
    ]);
  });
});

describe("messageArea", () => {
  it("places each message next to the section it is about", () => {
    expect(messageArea("The effective date can't be before the current revision (2026-02-01).")).toBe("details");
    expect(messageArea("Payroll up to 2026-01-31 is already finalised for this employee.")).toBe("details");
    expect(messageArea("Same effective date as the current revision: this revision replaces it.")).toBe("details");
    expect(messageArea("Annual CTC must be greater than zero.")).toBe("details");
    expect(messageArea("Annual earnings (492000.00) do not equal the annual CTC (720000.00); difference 228000.00.")).toBe("summary");
    expect(messageArea("Annual CTC (300000.00) is lower than the annual earnings (337224.00); it can't be saved.")).toBe("summary");
    expect(messageArea("No Basic component: Basic, PF on Basic and every % of Basic component will be 0.")).toBe("summary");
    expect(messageArea('"HRA" appears more than once.')).toBe("components");
    expect(messageArea("A component is a % of Basic, but there is no enabled Basic component.")).toBe("components");
  });
});

describe("excludedWeekdaysLabel", () => {
  it("lists the non-payable weekdays in week order", () => {
    expect(excludedWeekdaysLabel(["sunday"])).toBe("Sunday");
    expect(excludedWeekdaysLabel(["sunday", "saturday"])).toBe("Saturday, Sunday");
    expect(excludedWeekdaysLabel([])).toBe("");
    expect(excludedWeekdaysLabel(undefined)).toBe("");
    expect(excludedWeekdaysLabel(["funday"])).toBe("");
  });
});

describe("payroll period labels", () => {
  it("uses the salary month (cycle end) and lists distinct months oldest first", () => {
    expect(salaryMonthLabel("2026-11-30")).toBe("November 2026");
    expect(salaryMonthLabel("2026-11-25")).toBe("November 2026");          // 26 Oct – 25 Nov
    expect(payrollPeriodsLabel(["2026-11-30", "2026-11-30"])).toBe("November 2026");
    expect(payrollPeriodsLabel(["2026-12-30", null, "2026-11-30"])).toBe("November 2026, December 2026");
    expect(payrollPeriodsLabel([null, undefined])).toBe("");
  });
});

describe("payslip acknowledgement labels", () => {
  it("tells a system acknowledgement from the employee's", () => {
    expect(acknowledgementLabel({ status: "acknowledged", acknowledgement_source: "deemed" })).toBe("Acknowledged (deemed)");
    expect(acknowledgementLabel({ status: "acknowledged", acknowledgement_source: "employee" })).toBe("Acknowledged");
    expect(acknowledgementLabel({ status: "acknowledged", acknowledgement_source: "" })).toBe("Acknowledged");   // older payslips
    expect(acknowledgementLabel({ status: "queried", acknowledgement_source: "" })).toBeNull();
  });

  it("works out the query window length", () => {
    expect(queryWindowHours({ sent_at: "2026-12-23T05:00:00Z", query_deadline: "2026-12-24T05:00:00Z" })).toBe(24);
    expect(queryWindowHours({ sent_at: null, query_deadline: "2026-12-24T05:00:00Z" })).toBeNull();
  });
});
