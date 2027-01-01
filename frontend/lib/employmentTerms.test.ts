import { describe, expect, it } from "vitest";
import { noticeLabel, periodChoices, probationEnd, probationLabel, PROBATION_MONTHS } from "./employmentTerms";

describe("probation and notice periods", () => {
  it("reads one month as 30 days, the default for a new employee", () => {
    expect(probationLabel("1")).toBe("30 days");
    expect(probationLabel(6)).toBe("6 months");
    expect([probationLabel(""), probationLabel(null), noticeLabel(undefined)]).toEqual(["", "", ""]);
    expect(noticeLabel(60)).toBe("60 days");
  });

  it("keeps a saved period that is not one of the usual choices", () => {
    expect(periodChoices(PROBATION_MONTHS, "2")).toEqual([1, 2, 3, 6, 12]);
    expect(periodChoices(PROBATION_MONTHS, "6")).toEqual(PROBATION_MONTHS);
    expect(periodChoices(PROBATION_MONTHS, "")).toEqual(PROBATION_MONTHS);
  });

  it("ends 30 days after joining for one month and on the same day of the month otherwise", () => {
    expect(probationEnd("2027-01-15", "1")).toBe("2027-02-14");
    expect(probationEnd("2027-01-15", "6")).toBe("2027-07-15");
    expect(probationEnd("2026-08-31", 6)).toBe("2027-02-28");
    expect([probationEnd("", "6"), probationEnd("2027-01-15", "")]).toEqual(["", ""]);
  });
});
