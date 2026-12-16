import { describe, expect, it } from "vitest";
import {
  emptyExperience,
  experiencePayload,
  experiencePeriod,
  experienceProblem,
  moveExperience,
  type ExperienceRecord,
} from "./experienceRecords";

const rec = (over: Partial<ExperienceRecord> = {}): ExperienceRecord => ({ ...emptyExperience(), employer: "Acme", ...over });
const TODAY = "2026-12-15";

describe("experiencePayload", () => {
  it("drops fully empty rows and trims text", () => {
    expect(experiencePayload([emptyExperience(), rec({ employer: "  Acme ", designation: " Dev ", from_date: "" })]))
      .toEqual([{ employer: "Acme", designation: "Dev", from_date: null, to_date: null, leaving_reason: "" }]);
  });

  it("never sends the id", () => {
    expect(experiencePayload([rec({ id: 4 })])[0]).not.toHaveProperty("id");
  });
});

describe("experienceProblem", () => {
  it("accepts valid records and an empty list", () => {
    expect(experienceProblem([], TODAY)).toBeNull();
    expect(experienceProblem([rec({ from_date: "2018-01-01", to_date: "2020-01-01" }), rec()], TODAY)).toBeNull();
  });

  it("names the record and the problem", () => {
    expect(experienceProblem([rec(), rec({ employer: "", designation: "Dev" })], TODAY)).toBe("Experience 2: Employer is required.");
    expect(experienceProblem([rec({ from_date: "2021-01-01", to_date: "2020-01-01" })], TODAY))
      .toBe("Experience 1: From date must be on or before To date.");
    expect(experienceProblem([rec({ to_date: "2027-01-01" })], TODAY)).toBe("Experience 1: To date cannot be in the future.");
    expect(experienceProblem([rec({ employer: "x".repeat(201) })], TODAY)).toContain("at most 200");
    expect(experienceProblem(Array.from({ length: 21 }, () => rec()), TODAY)).toContain("at most 20");
  });
});

describe("experiencePeriod", () => {
  it("formats ranges", () => {
    expect(experiencePeriod({ from_date: "2018-01-01", to_date: "2020-06-30" })).toBe("Jan 2018 – Jun 2020");
    expect(experiencePeriod({ from_date: "2018-01-01", to_date: null })).toBe("Jan 2018 – Present");
    expect(experiencePeriod({ from_date: null, to_date: null })).toBe("");
  });
});

describe("moveExperience", () => {
  it("swaps neighbours and ignores moves past the ends", () => {
    const list = [rec({ employer: "A" }), rec({ employer: "B" })];
    expect(moveExperience(list, 0, 1).map(r => r.employer)).toEqual(["B", "A"]);
    expect(moveExperience(list, 0, -1)).toBe(list);
  });
});
