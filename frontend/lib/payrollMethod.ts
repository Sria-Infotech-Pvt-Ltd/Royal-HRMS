// How a payroll run's pay was calculated (PayrollCycle.payroll_method, set only by the server). Payroll does not depend on
// attendance: every run created now is attendance free, with no loss of pay. "attendance_based" marks history, a run calculated
// with attendance loss of pay before December 2026, whose stored LOP figures the screens still show exactly as they were.
import type { PayrollMethod } from "@/types/payroll";

/** True only for a historical run calculated with attendance; a new run, or one with no value, is attendance free. */
export function isAttendanceBasedRun(cycle: { payroll_method?: PayrollMethod } | null | undefined): boolean {
  return cycle?.payroll_method === "attendance_based";
}
