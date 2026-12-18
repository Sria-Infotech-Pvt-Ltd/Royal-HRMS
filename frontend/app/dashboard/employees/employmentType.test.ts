import { describe, expect, it } from "vitest";
import { employmentTypePayload, formatEmploymentTypeHistory, PROFILE_SECTIONS } from "./_data";

describe("Full-time / Part-time on the Employee Profile", () => {
  const base = { employmentType: "Full-time", employmentTypeFrom: "2025-01-01", recalculateAttendance: "no" };

  it("sends nothing when the type and date are unchanged or not set", () => {
    expect(employmentTypePayload(base, base)).toEqual({});
    expect(employmentTypePayload({ employmentType: "" }, {})).toEqual({});
  });

  it("sends the new type with its date and the recalculation choice", () => {
    expect(employmentTypePayload(
      { employmentType: "Part-time", employmentTypeFrom: "2026-12-01", recalculateAttendance: "yes" }, base,
    )).toEqual({ employment_type: "Part-time", employment_type_effective_from: "2026-12-01", recalculate_attendance: true });
  });

  it("a blank date means today; converting back to Full-time works the same way", () => {
    expect(employmentTypePayload({ employmentType: "Part-time", employmentTypeFrom: "" }, base))
      .toEqual({ employment_type: "Part-time", employment_type_effective_from: null, recalculate_attendance: false });
    const pt = { employmentType: "Part-time", employmentTypeFrom: "2026-12-01" };
    expect(employmentTypePayload({ employmentType: "Full-time", employmentTypeFrom: "2027-03-01" }, pt))
      .toMatchObject({ employment_type: "Full-time", employment_type_effective_from: "2027-03-01" });
  });

  it("formats the history oldest first", () => {
    expect(formatEmploymentTypeHistory(undefined)).toBe("");
    expect(formatEmploymentTypeHistory([
      { employment_type: "Full-time", effective_from: "2025-01-01" },
      { employment_type: "Part-time", effective_from: "2026-12-01" },
    ])).toBe("Full-time from 2025-01-01 → Part-time from 2026-12-01");
  });

  it("shows the Employee Type and Full-time / Part-time fields on the profile", () => {
    const personal = PROFILE_SECTIONS.find(s => s.id === "personal");
    const keys = personal && personal.kind === "grid" ? personal.fields.map(f => f.key) : [];
    expect(keys).toEqual(expect.arrayContaining([
      "employeeType", "employmentType", "employmentTypeFrom", "recalculateAttendance", "employmentTypeHistory",
    ]));
    const values = (key: string) => personal && personal.kind === "grid"
      ? personal.fields.find(f => f.key === key)?.options?.map(o => o.value) : [];
    expect(values("employeeType")).toEqual(["", "Permanent", "Contract", "Intern", "Probation"]);
    expect(values("employmentType")).toEqual(["", "Full-time", "Part-time"]);
  });
});
