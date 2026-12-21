import { describe, expect, it } from "vitest";
import { isAttendanceBasedRun } from "./payrollMethod";

describe("isAttendanceBasedRun", () => {
  it("is true only for a historical run stored as attendance based", () => {
    expect(isAttendanceBasedRun({ payroll_method: "attendance_based" })).toBe(true);
    expect(isAttendanceBasedRun({ payroll_method: "without_attendance" })).toBe(false);
  });

  it("treats a run with no stored value, or no run yet, as attendance free", () => {
    expect(isAttendanceBasedRun({})).toBe(false);
    expect(isAttendanceBasedRun(null)).toBe(false);
    expect(isAttendanceBasedRun(undefined)).toBe(false);
  });
});
