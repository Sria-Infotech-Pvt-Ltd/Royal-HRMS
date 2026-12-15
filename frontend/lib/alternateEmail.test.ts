// Alternative email: the same rules and messages as the backend.
import { describe, expect, it } from "vitest";
import { ALTERNATE_EMAIL_MESSAGES as M, alternateEmailError } from "./alternateEmail";

describe("alternateEmailError", () => {
  it("is optional", () => {
    expect(alternateEmailError("")).toBeNull();
    expect(alternateEmailError("   ")).toBeNull();
    expect(alternateEmailError(null)).toBeNull();
    expect(alternateEmailError(undefined, "me@test.com")).toBeNull();
  });

  it("accepts a valid address, ignoring surrounding spaces", () => {
    expect(alternateEmailError("  me.personal@test.com ", "me@test.com")).toBeNull();
  });

  it("rejects an invalid address", () => {
    for (const bad of ["plain", "a@b", "@test.com", "me@", "me @test.com"]) {
      expect(alternateEmailError(bad)).toBe(M.invalid);
    }
  });

  it("rejects more than 254 characters", () => {
    expect(alternateEmailError(`${"a".repeat(250)}@x.com`)).toBe(M.tooLong);
  });

  it("rejects the primary email, case-insensitively", () => {
    expect(alternateEmailError("ME@Test.com", " me@test.com ")).toBe(M.samePrimary);
  });

  it("uses the exact messages the backend returns", () => {
    expect(M).toEqual({
      invalid: "Please enter a valid alternative email address.",
      tooLong: "Email address cannot exceed 254 characters.",
      samePrimary: "Alternative email must be different from your primary email.",
      taken: "This email address is already associated with another employee.",
    });
  });
});
