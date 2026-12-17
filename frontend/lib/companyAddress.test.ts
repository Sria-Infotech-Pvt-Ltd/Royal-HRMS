import { describe, expect, it } from "vitest"
import { registeredOfficeAddress } from "./companyAddress"

describe("registeredOfficeAddress", () => {
  it("joins address, city, state and PIN", () => {
    expect(registeredOfficeAddress({ address: "12 Main Road", city: "Pune", state: "Maharashtra", pin_code: "411001" }))
      .toBe("12 Main Road, Pune, Maharashtra, 411001")
  })
  it("prints a place typed into two fields once", () => {
    expect(registeredOfficeAddress({ address: "12 Main Road, Pune", city: "pune", state: "", pin_code: "411001" })).toBe("12 Main Road, Pune, 411001")
  })
  it("is empty with no company", () => {
    expect(registeredOfficeAddress(null)).toBe("")
  })
})
