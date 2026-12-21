import { describe, expect, it } from "vitest"
import {
  EMPTY_FILTERS, cycleProgress, daysBetween, hasActiveFilters, needsHr, parseDay, percentOf, queueQuery, relativeDay, stageCounts,
  stageMeta,
} from "./performanceHub"

const cycle = { period_start: "2026-10-01", period_end: "2026-12-31", self_review_due: "2026-11-15", manager_review_due: "2026-12-01" }
const day = (iso: string) => parseDay(iso) as Date

describe("where an appraisal is", () => {
  it("knows every backend status and falls back to the first for anything else", () => {
    expect(stageMeta("final_approval").short).toBe("Final approval")
    expect(stageMeta("cancelled").tone).toBe("error")
  })

  it("counts every status, leaving cancelled ones out of the total", () => {
    const counts = stageCounts({ not_started: 2, self_review: 1, hr_calibration: 3, cancelled: 4 })
    expect(counts).toMatchObject({ total: 6, not_started: 2, self_review: 1, hr_calibration: 3, approved: 0, cancelled: 4 })
    expect(stageCounts(null).total).toBe(0)
  })

  it("says HR is needed to calibrate or to publish, and at no other status", () => {
    expect(needsHr("hr_calibration")).toBe(true)
    expect(needsHr("approved")).toBe(true)
    for (const other of ["not_started", "self_review", "final_approval", "published", "acknowledged"] as const) expect(needsHr(other)).toBe(false)
  })

  it("rounds a share to a whole percent and copes with no total", () => {
    expect(percentOf(1, 3)).toBe(33)
    expect(percentOf(5, 0)).toBe(0)
    expect(percentOf(9, 3)).toBe(100)
  })
})

describe("the queue filters", () => {
  it("reports a filter as active only when something besides the page narrows the list", () => {
    expect(hasActiveFilters(EMPTY_FILTERS)).toBe(false)
    expect(hasActiveFilters({ ...EMPTY_FILTERS, page: 4 })).toBe(false)
    expect(hasActiveFilters({ ...EMPTY_FILTERS, search: "  " })).toBe(false)
    expect(hasActiveFilters({ ...EMPTY_FILTERS, card: "hr_pending" })).toBe(true)
  })

  it("sends only the filters that are set, with the search trimmed", () => {
    const query = new URLSearchParams(queueQuery({ ...EMPTY_FILTERS, branch: "3", search: " asha ", page: 2 }, 20))
    expect(Object.fromEntries(query)).toEqual({ page: "2", page_size: "20", branch: "3", search: "asha" })
  })
})

describe("cycle dates", () => {
  it("reads a date and refuses anything else", () => {
    expect(parseDay("2026-11-05")?.getDate()).toBe(5)
    expect(parseDay("2026-11-05T10:00:00Z")?.getMonth()).toBe(10)
    for (const bad of ["", "soon", null, undefined, "05-11-2026"]) expect(parseDay(bad as never)).toBeNull()
  })

  it("counts whole days between two dates, ignoring the time of day", () => {
    expect(daysBetween(day("2026-11-01"), day("2026-11-11"))).toBe(10)
    expect(daysBetween(new Date(2026, 10, 1, 23, 59), new Date(2026, 10, 2, 0, 1))).toBe(1)
    expect(daysBetween(day("2026-11-11"), day("2026-11-01"))).toBe(-10)
  })

  it("places today and the due dates along a running cycle", () => {
    const progress = cycleProgress(cycle, day("2026-11-15"))
    expect(progress?.phase).toBe("running")
    expect(progress?.daysLeft).toBe(46)
    expect(Math.round(progress?.percent ?? 0)).toBe(Math.round((45 / 91) * 100))
    expect(progress?.milestones.map(item => [item.key, item.state])).toEqual([["start", "done"], ["self", "next"], ["manager", "later"], ["end", "later"]])
  })

  it("knows a cycle that has not started and one that has ended", () => {
    expect(cycleProgress(cycle, day("2026-09-20"))).toMatchObject({ phase: "upcoming", percent: 0 })
    expect(cycleProgress(cycle, day("2027-01-10"))).toMatchObject({ phase: "ended", daysLeft: 0, percent: 100 })
  })

  it("gives no timeline for dates that cannot make one", () => {
    expect(cycleProgress({ ...cycle, period_end: "2026-10-01" }, day("2026-11-01"))).toBeNull()
    expect(cycleProgress({ ...cycle, period_start: "" }, day("2026-11-01"))).toBeNull()
  })

  it("phrases how close a date is", () => {
    const today = day("2026-11-10")
    expect(relativeDay("2026-11-10", today)).toBe("today")
    expect(relativeDay("2026-11-11", today)).toBe("tomorrow")
    expect(relativeDay("2026-11-09", today)).toBe("yesterday")
    expect(relativeDay("2026-11-15", today)).toBe("in 5 days")
    expect(relativeDay("2026-11-05", today)).toBe("5 days ago")
    expect(relativeDay("nope", today)).toBe("")
  })
})
