// The Basic pay dialog's breakup as the backend payroll engine calculates it (POST /payroll/salary-preview/, the same
// calculation the payroll run uses). Nothing is calculated here: the engine's rows are only placed on the dialog's table
// lines, under the line codes its "visible lines" setting already uses.

import { tr } from "@/lib/i18n/tr"
import { componentNote, type PayBreakup, type PayLine, type PayStructureComponent } from "@/lib/payBreakup"
import type { CtcPreview, CtcPreviewRow } from "@/types/payrollCtc"

const EMPLOYER_CODES: Record<string, string> = {
  pf_epf: "5000", pf_eps: "5010", gratuity: "5100", esi: "5200", edli: "5300", pf_admin: "5310", lwf: "5400",
}
const DEDUCTION_CODES: Record<string, string> = { pf: "6000", vpf: "6010", esi: "6100", pt: "6200", lwf: "6300" }

/** The "Basic Pay Editor Fields" line code of an engine employer-contribution or deduction row; undefined when the row is
 *  not one of those lines (income tax), so the setting cannot hide it. */
export function previewLineCode(section: "employer" | "deduction", key: string): string | undefined {
  return (section === "employer" ? EMPLOYER_CODES : DEDUCTION_CODES)[key]
}

export const EMPTY_BREAKUP: PayBreakup = {
  earnings: [], employer: [], deductions: [], gross: 0, employerTotal: 0, deductionTotal: 0, monthlyCtc: 0, net: 0,
}

const monthly = (row: CtcPreviewRow) => Number(row.monthly)

function earningLine(row: CtcPreviewRow, component: PayStructureComponent | undefined): PayLine {
  const code = row.code || component?.code || row.key
  const balances = row.calculation_type === "balance_to_ctc"
  return {
    code, name: row.label, amount: monthly(row),
    // The balancing component is whatever is left of the CTC, so it cannot be typed over.
    editable: !balances, ...(balances ? {} : { key: code }),
    note: component ? componentNote(component) : "", structureComponent: true,
  }
}

function employerLine(row: CtcPreviewRow): PayLine {
  return {
    code: EMPLOYER_CODES[row.key] ?? row.key, name: row.label, amount: monthly(row), editable: false,
    note: row.included_in_ctc ? tr("Included in CTC") : tr("Paid on top of CTC"),
  }
}

/** The engine's preview as the dialog's tables. Income tax is left out: the dialog shows pay before income tax. */
export function breakupFromEngine(preview: CtcPreview, components: PayStructureComponent[]): PayBreakup {
  const byId = new Map(components.map(component => [component.id, component]))
  const earnings = preview.earnings.map(row => earningLine(row, byId.get(row.key)))
  const employer = preview.employer_contributions.map(employerLine)
  const deductions: PayLine[] = preview.employee_deductions
    .filter(row => row.key !== "tds")
    .map(row => ({ code: DEDUCTION_CODES[row.key] ?? row.key, name: row.label, amount: monthly(row), editable: false, note: "" }))
  const gross = Number(preview.summary.gross_monthly)
  const deductionTotal = deductions.reduce((sum, line) => sum + line.amount, 0)
  return {
    earnings, employer, deductions, gross, deductionTotal,
    // Gross + the contributions paid out of CTC = the monthly CTC; anything paid on top of CTC is listed but not added.
    employerTotal: Number(preview.summary.included_employer_contributions_monthly),
    monthlyCtc: Number(preview.summary.monthly_ctc),
    net: gross - deductionTotal,
  }
}
