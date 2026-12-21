import { readFileSync } from "node:fs"
import path from "node:path"
import { describe, expect, it } from "vitest"
import { CAT_BADGE, CAT_LABEL, CATEGORIES, FILTERS, categoryLabel } from "./announcementCategories"

describe("announcement categories", () => {
  it("lists the nine types with the labels people read", () => {
    expect(CATEGORIES.map(option => [option.value, option.label])).toEqual([
      ["general", "General Announcement"], ["policy", "Company Policy"], ["event", "Company Event"], ["celebration", "Celebration"],
      ["holiday", "Holiday Notice"], ["payroll", "Payroll & Benefits"], ["urgent", "Urgent"],
      ["important_update", "Important Update"], ["emergency", "Emergency Notice"],
    ])
  })

  it("gives every type a label, a badge colour and a pill, and no value twice", () => {
    const values = CATEGORIES.map(option => option.value)
    expect(new Set(values).size).toBe(values.length)
    for (const option of CATEGORIES) {
      expect(CAT_LABEL[option.value]).toBe(option.label)
      expect(CAT_BADGE[option.value]).toMatch(/^badge-/)
    }
    expect(FILTERS.map(filter => filter.value)).toEqual(["", ...values])
    expect(FILTERS[0].label).toBe("All Posts")
  })

  it("shows Urgent and Emergency in red so they stand out, and gives each colour to a sensible type", () => {
    expect(CAT_BADGE.urgent).toBe("badge-error")
    expect(CAT_BADGE.emergency).toBe("badge-error")
    expect(CAT_BADGE.payroll).toBe("badge-teal")
  })

  it("turns a word from the server into its label, and shows an unknown word as it is rather than hiding it", () => {
    expect(categoryLabel("event")).toBe("Company Event")
    expect(categoryLabel("holiday")).toBe("Holiday Notice")
    expect(categoryLabel("something-new")).toBe("something-new")
  })

  it("matches the server's list exactly, so the two can never drift apart", () => {
    const source = readFileSync(path.resolve(__dirname, "../../backend/apps/announcements/models.py"), "utf8")
    const constants = new Map([...source.matchAll(/^\s*(CATEGORY_[A-Z_]+)\s*=\s*'([a-z_]+)'/gm)].map(match => [match[1], match[2]]))
    const serverChoices = [...source.matchAll(/^\s*\((CATEGORY_[A-Z_]+),\s*'([^']+)'\)/gm)].map(match => [constants.get(match[1]), match[2]])
    expect(serverChoices.length).toBeGreaterThan(0)
    expect(CATEGORIES.map(option => [option.value, option.label])).toEqual(serverChoices)
  })
})
