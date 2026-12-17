import { describe, expect, it } from "vitest";
import { checkDays } from "./PayrollDaysPanel";

describe("Payroll Days entry check", () => {
  it("accepts whole and half days up to the eligible days", () => {
    expect(checkDays("0", 30)).toBeNull();
    expect(checkDays("2.5", 30)).toBeNull();
    expect(checkDays("30", 30)).toBeNull();
  });
  it("refuses blanks, negatives, other fractions and more than the eligible days", () => {
    expect(checkDays("", 30)).toMatch(/Enter/);
    expect(checkDays("-1", 30)).toMatch(/negative/);
    expect(checkDays("0.3", 30)).toMatch(/half days/);
    expect(checkDays("31", 30)).toMatch(/eligible days \(30\)/);
  });
});
