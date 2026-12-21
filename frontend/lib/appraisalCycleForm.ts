// The New review cycle form: its values and the request body the API expects (backend CycleWriteSerializer).
// An empty eligibility list means "no restriction" on that dimension.

import type { CycleType } from "@/types/performanceHub"

export interface PickedPerson { uuid: string; name: string; code: string }

export interface CycleForm {
  name: string
  cycle_type: CycleType
  template: string
  period_start: string
  period_end: string
  self_review_due: string
  manager_review_due: string
  hr_calibration_due: string
  publication_date: string
  branches: number[]
  /** Comma-separated, as typed. */
  departments: string
  employee_types: string[]
  selected: PickedPerson[]
  min_service_days: string
  requires_final_approval: boolean
  allow_qualitative_review: boolean
  allow_disagreement: boolean
}

export const EMPTY_CYCLE_FORM: CycleForm = {
  name: "", cycle_type: "annual", template: "",
  period_start: "", period_end: "", self_review_due: "", manager_review_due: "", hr_calibration_due: "", publication_date: "",
  branches: [], departments: "", employee_types: [], selected: [], min_service_days: "0",
  requires_final_approval: true, allow_qualitative_review: false, allow_disagreement: true,
}

/** The required fields are filled in (the server checks the date order and everything else). */
export function isCycleFormReady(form: CycleForm): boolean {
  return [form.name, form.period_start, form.period_end, form.self_review_due, form.manager_review_due].every(value => value.trim() !== "")
}

export function cyclePayload(form: CycleForm): Record<string, unknown> {
  const departments = form.departments.split(",").map(name => name.trim()).filter(Boolean)
  const days = Number.parseInt(form.min_service_days, 10)
  return {
    name: form.name.trim(), cycle_type: form.cycle_type, template: form.template || null,
    period_start: form.period_start, period_end: form.period_end,
    self_review_due: form.self_review_due, manager_review_due: form.manager_review_due,
    hr_calibration_due: form.hr_calibration_due || null, publication_date: form.publication_date || null,
    branches: form.branches, departments: Array.from(new Set(departments)), employee_types: form.employee_types,
    selected_employees: form.selected.map(person => person.uuid),
    min_service_days: Number.isFinite(days) && days >= 0 ? days : 0,
    requires_final_approval: form.requires_final_approval,
    allow_qualitative_review: form.allow_qualitative_review,
    allow_disagreement: form.allow_disagreement,
  }
}

/** A list with `item` added, or taken out when it is already there. */
export function toggled<Item>(list: Item[], item: Item): Item[] {
  return list.includes(item) ? list.filter(entry => entry !== item) : [...list, item]
}
