// The Basic pay dialog's breakup shapes: its table lines, their codes, and how a structure component's rule is described.
// The amounts themselves always come from the backend payroll engine (lib/payBreakupFromEngine.ts maps its preview onto
// these lines): nothing is calculated in the browser, so the dialog can never disagree with the payroll run.

import { tr } from "@/lib/i18n/tr"

export type OverrideKey = string
export type EarningOverrides = Partial<Record<OverrideKey, number>>

export interface PayStructureComponent {
  id: string
  code: string
  name: string
  component_type: "earning" | "deduction" | "allowance"
  calculation_type:
    | "percentage_of_ctc"
    | "percentage_of_basic"
    | "percentage_of_basic_plus_da"
    | "fixed"
    | "fixed_annual"
    | "balance_to_ctc"
    | "metro_hra_of_basic"
    | "percentage_of_gross"
  value: string
  is_taxable: boolean
  is_active: boolean
  order: number
  effective_from: string
  reset_override: boolean
}

export const PAY_BREAKUP_LINE_GROUPS = [
  {
    label: "Earnings",
    lines: [
      { code: "1000", name: "Basic Pay" },
      { code: "1010", name: "Dearness Allowance" },
      { code: "1100", name: "House Rent Allowance" },
      { code: "1200", name: "Conveyance Allowance" },
      { code: "1300", name: "Medical Allowance" },
      { code: "1350", name: "Leave Travel Allowance" },
      { code: "1400", name: "Special Allowance" },
    ],
  },
  {
    label: "Employer Contributions",
    lines: [
      { code: "5000", name: "Employer PF (EPF)" },
      { code: "5010", name: "Employer Pension (EPS)" },
      { code: "5100", name: "Gratuity Provision" },
      { code: "5200", name: "Employer ESI" },
      { code: "5300", name: "EDLI" },
      { code: "5310", name: "PF admin charges" },
      { code: "5400", name: "Employer LWF" },
    ],
  },
  {
    label: "Statutory Deductions",
    lines: [
      { code: "6000", name: "Employee PF" },
      { code: "6010", name: "Voluntary PF (VPF)" },
      { code: "6100", name: "Employee ESI" },
      { code: "6200", name: "Professional Tax" },
      { code: "6300", name: "Employee LWF" },
    ],
  },
] as const

export const DEFAULT_VISIBLE_PAY_LINE_CODES = PAY_BREAKUP_LINE_GROUPS.flatMap(
  group => group.lines.map(line => line.code),
)

export interface PayLine {
  code: string
  name: string
  amount: number
  editable: boolean
  /** Present only on editable earnings — the key an override is stored under. */
  key?: OverrideKey
  note: string
  structureComponent?: boolean
}

export interface PayBreakup {
  earnings: PayLine[]
  employer: PayLine[]
  deductions: PayLine[]
  gross: number
  employerTotal: number
  deductionTotal: number
  monthlyCtc: number
  net: number
}

/** How a structure component is worked out, in words, for the table's BASIS column. */
export function componentNote(component: PayStructureComponent): string {
  switch (component.calculation_type) {
    case "percentage_of_ctc": return tr("{value}% of CTC", { value: component.value })
    case "percentage_of_basic": return tr("{value}% of Basic", { value: component.value })
    case "percentage_of_basic_plus_da": return tr("{value}% of Basic+DA", { value: component.value })
    case "percentage_of_gross": return tr("{value}% of Gross", { value: component.value })
    case "metro_hra_of_basic": return tr("50% / 40% of Basic by location")
    case "balance_to_ctc": return tr("Balances earnings to CTC")
    case "fixed": return tr("Fixed monthly amount")
    case "fixed_annual": return tr("Fixed yearly amount, paid monthly")
  }
}
