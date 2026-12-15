import { describe, expect, it } from "vitest"
import { decodeUserCookie, encodeUserCookie, USER_COOKIE, type UserInfo } from "@/lib/auth"

function person(permissionCount: number): UserInfo {
  return {
    userId: "6f1c2b9e-0d4a-4c1e-9a55-2f7d8e3b1a10", email: "someone@example.com", name: "Some One", designation: "Administrator", branch: "Head Office",
    permissions: Array.from({ length: permissionCount }, (_, index) => `area${index % 9}.action_${index}`),
    onboarding_status: "complete", requires_self_service_onboarding: false, assessment_status: "complete",
    can_manage_team: true, can_manage_branch: true, is_superuser: true,
  }
}

describe("user cookie", () => {
  it("round-trips the person and their permissions", () => {
    const user = person(25)
    expect(decodeUserCookie<UserInfo>(encodeUserCookie(user))).toEqual(user)
  })

  it("still reads the older cookie, where permissions were a JSON array", () => {
    const old = encodeURIComponent(JSON.stringify({ ...person(3) }))
    expect(decodeUserCookie<UserInfo>(old).permissions).toHaveLength(3)
  })

  it("handles a person with no permissions", () => {
    expect(decodeUserCookie<UserInfo>(encodeUserCookie(person(0))).permissions).toEqual([])
  })

  it("stays well inside the 4096 bytes browsers accept with 150 permissions (there are 130 today, about 20 characters each)", () => {
    const size = USER_COOKIE.length + 1 + encodeUserCookie(person(150)).length
    expect(size).toBeLessThan(4000)
  })

  it("would not have fit as a plain JSON array (the old format)", () => {
    const old = USER_COOKIE.length + 1 + encodeURIComponent(JSON.stringify(person(150))).length
    expect(old).toBeGreaterThan(4096)
  })
})
