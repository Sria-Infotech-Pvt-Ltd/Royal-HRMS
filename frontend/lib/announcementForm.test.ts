import { describe, expect, it } from "vitest"
import { EMPTY_FORM, audienceFields, requestFields, serverFieldErrors, validateForm, type FormState } from "./announcementForm"
import { joinLocal, publishResultMessage, splitLocal } from "./announcementLifecycle"

const FILLED: FormState = { ...EMPTY_FORM, title: "Office closed", body: "Diwali", category: "holiday" }
const NOW = new Date("2026-12-12T10:00:00").getTime()

describe("validateForm", () => {
  it("needs a title, a body and a category", () => {
    expect(Object.keys(validateForm(EMPTY_FORM, NOW)).sort()).toEqual(["body", "category", "title"])
    expect(validateForm(FILLED, NOW)).toEqual({})
  })

  it("refuses an expiry on or before the publish time, or in the past when publishing now", () => {
    expect(validateForm({ ...FILLED, publish_date: "2026-12-20", publish_time: "09:00", expires_date: "2026-12-19" }, NOW).expires_date).toBeTruthy()
    expect(validateForm({ ...FILLED, expires_date: "2026-12-01" }, NOW).expires_date).toBeTruthy()
    expect(validateForm({ ...FILLED, publish_date: "2026-12-20", publish_time: "09:00", expires_date: "2026-12-20" }, NOW)).toEqual({})
  })

  it("does not re-check an expiry the announcement already had", () => {
    expect(validateForm({ ...FILLED, expires_date: "2026-12-01" }, NOW, "2026-12-01")).toEqual({})
  })
})

describe("requestFields", () => {
  it("sends the button's action, leaves it out for Save Changes, and keeps email off by default", () => {
    expect(requestFields(FILLED, "draft").action).toBe("draft")
    expect(requestFields(FILLED, "publish").action).toBe("publish")
    expect(requestFields(FILLED, "save").action).toBeNull()
    expect(requestFields(FILLED, "publish")).toMatchObject({ send_email: false, notify_in_app: true, priority: "normal", publish_at: null, expires_at: null })
  })

  it("derives the audience: department wins, then a branch, otherwise everyone", () => {
    expect(audienceFields({ ...FILLED, visibility: "department", target_org_unit: "u1", target_branch: "4" })).toEqual({ visibility: "department", target_org_unit: "u1", target_branch: null })
    expect(audienceFields({ ...FILLED, target_branch: "4" })).toEqual({ visibility: "branch", target_branch: 4, target_org_unit: null })
    expect(audienceFields(FILLED)).toEqual({ visibility: "all", target_branch: null, target_org_unit: null })
  })
})

describe("serverFieldErrors", () => {
  it("puts the server's messages on the matching form fields", () => {
    expect(serverFieldErrors({ expires_at: ["Too early."], title: "Required.", unknown: "x" })).toEqual({ expires_date: "Too early.", title: "Required." })
    expect(serverFieldErrors(null)).toEqual({})
  })
})

describe("local date and time", () => {
  it("round-trips a local date and time through ISO", () => {
    expect(splitLocal(joinLocal("2026-12-24", "17:30"))).toEqual({ date: "2026-12-24", time: "17:30" })
    expect(joinLocal("", "10:00")).toBeNull()
    expect(splitLocal(null)).toEqual({ date: "", time: "" })
  })

  it("describes what publishing did", () => {
    const base = { changed: true, notified: 0, publish_at: null, published_at: null }
    expect(publishResultMessage({ ...base, status: "published", recipients: 12 })).toBe("Published to 12 employees.")
    expect(publishResultMessage({ ...base, status: "published", recipients: 1 })).toBe("Published to 1 employee.")
    expect(publishResultMessage({ ...base, status: "published", recipients: 12, changed: false })).toContain("already published")
    expect(publishResultMessage({ ...base, status: "scheduled", recipients: 0, publish_at: "2026-12-24T09:00:00Z" })).toMatch(/^Scheduled for /)
  })
})
