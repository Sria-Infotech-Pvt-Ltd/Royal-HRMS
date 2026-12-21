import { describe, expect, it } from "vitest"
import { componentNote, type PayStructureComponent } from "./payBreakup"
import { breakupFromEngine } from "./payBreakupFromEngine"
import type { CtcPreview, CtcPreviewRow } from "@/types/payrollCtc"

function component(overrides: Partial<PayStructureComponent> & Pick<PayStructureComponent, "id" | "code" | "name" | "calculation_type" | "value">): PayStructureComponent {
  return { component_type: "earning", is_taxable: true, is_active: true, order: 0, effective_from: "2026-01-01", reset_override: false, ...overrides }
}

const BASIC = component({ id: "c-basic", code: "basic", name: "Basic", calculation_type: "percentage_of_ctc", value: "40" })
const HRA = component({ id: "c-hra", code: "hra", name: "HRA", calculation_type: "percentage_of_ctc", value: "16" })
const SPECIAL = component({ id: "c-special", code: "special-allowance", name: "Special Allowance", calculation_type: "balance_to_ctc", value: "0" })

const row = (key: string, label: string, monthly: string, extra: Partial<CtcPreviewRow> = {}): CtcPreviewRow =>
  ({ key, label, monthly, annual: String(Number(monthly) * 12), ...extra })

// What the engine answers for 3,60,000 a year (30,000 a month) on Basic 40% / HRA 16% of CTC / Special balancing, with
// employer PF and gratuity paid out of CTC: these figures are the engine's, the mapping must not change them.
const PREVIEW: CtcPreview = {
  calculation_version: "2026.12",
  period: { start: "2027-12-01", end: "2027-12-31" },
  structure: { id: "s1", name: "Earning", source: "default" },
  summary: {
    annual_ctc: "360000.00", annual_variable_pay: "0.00", monthly_ctc: "30000.00", monthly_fixed_ctc: "30000.00",
    annual_fixed_ctc: "360000.00", gross_monthly: "26373.00", gross_annual: "316476.00",
    employee_deductions_monthly: "2789.00", employee_deductions_annual: "33468.00",
    employer_contributions_monthly: "3843.00", employer_contributions_annual: "46116.00",
    included_employer_contributions_monthly: "3627.00", net_monthly: "23584.00", net_annual: "283008.00",
    net_is_estimated: true,
  },
  earnings: [
    row("c-basic", "Basic", "12000.00", { code: "basic", calculation_type: "percentage_of_ctc" }),
    row("c-hra", "HRA", "4800.00", { code: "hra", calculation_type: "percentage_of_ctc" }),
    row("c-special", "Special Allowance", "9573.00", { code: "special-allowance", calculation_type: "balance_to_ctc" }),
  ],
  employer_contributions: [
    row("pf_eps", "Employer pension (EPS)", "1797.00", { included_in_ctc: true }),
    row("pf_epf", "Employer PF (EPF)", "792.00", { included_in_ctc: true }),
    row("edli", "EDLI", "108.00", { included_in_ctc: false }),
    row("gratuity", "Gratuity provision", "1038.00", { included_in_ctc: true }),
  ],
  employee_deductions: [
    row("pf", "Employee PF", "2589.00"),
    row("pt", "Professional tax", "200.00"),
    row("tds", "Income tax (TDS, estimated)", "0.00", { estimated: true }),
  ],
  issues: [],
}

describe("Basic pay breakup from the payroll engine", () => {
  const pay = breakupFromEngine(PREVIEW, [BASIC, HRA, SPECIAL])

  it("shows the engine's amounts unchanged, in its order", () => {
    expect(pay.earnings.map(line => [line.name, line.amount])).toEqual([["Basic", 12000], ["HRA", 4800], ["Special Allowance", 9573]])
    expect(pay.gross).toBe(26373)
    expect(pay.monthlyCtc).toBe(30000)
  })

  it("lets HR type over a component but not the balancing one, keyed by the component code", () => {
    const [basic, , special] = pay.earnings
    expect(basic.editable).toBe(true)
    expect(basic.key).toBe("basic")
    expect(special.editable).toBe(false)
    expect(special.key).toBeUndefined()
  })

  it("describes each component's rule from the structure", () => {
    expect(pay.earnings[0].note).toBe(componentNote(BASIC))
    expect(componentNote({ ...BASIC, calculation_type: "percentage_of_gross", value: "10" })).toContain("10")
  })

  it("puts the employer rows under the codes the visible-lines setting uses", () => {
    expect(pay.employer.map(line => line.code)).toEqual(["5010", "5000", "5300", "5100"])
  })

  it("counts only the contributions paid out of CTC towards the monthly CTC", () => {
    expect(pay.employerTotal).toBe(3627)
    expect(pay.gross + pay.employerTotal).toBe(pay.monthlyCtc)
  })

  it("leaves income tax out, as the dialog shows pay before income tax", () => {
    expect(pay.deductions.map(line => line.code)).toEqual(["6000", "6200"])
    expect(pay.deductionTotal).toBe(2789)
    expect(pay.net).toBe(26373 - 2789)
  })
})
