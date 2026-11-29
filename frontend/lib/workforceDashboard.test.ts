import { describe, expect, it } from "vitest";
import {
  attendanceChangePoints, lastPeriodChange, localIsoDate, payrollSteps, pipelineStages, priorityItems, upcomingEvents,
} from "./workforceDashboard";
import type { DashboardOverview, HRActionQueue } from "@/types/dashboard";

const overview = (changes: Partial<DashboardOverview> = {}): DashboardOverview => ({
  total_headcount: 100, new_this_month: 2, present_today: 90, attendance_pct: 90, payroll_ready: 98, payroll_total: 100,
  payroll_blocked: 2, onboarding_in_progress: 1, joining_this_week: 0, attendance_exceptions_today: 0, open_requests: 3,
  compliance_pct: 100, weekly_attendance: [], ...changes,
});

const queue = (changes: Partial<HRActionQueue> = {}): HRActionQueue => ({
  total_pending: 0, candidate_reviews: 0, leave_approvals: 0, attendance_corrections: 0, expense_claims: 0,
  onboarding_reviews: 0, separation_requests: 0, ...changes,
});

describe("lastPeriodChange", () => {
  it("compares the last month with the one before it", () => {
    expect(lastPeriodChange([{ label: "Oct", count: 120 }, { label: "Nov", count: 127 }])).toEqual({ pct: 5.8, isUp: true });
    expect(lastPeriodChange([{ label: "Oct", count: 10 }, { label: "Nov", count: 8 }])).toEqual({ pct: -20, isUp: false });
  });

  it("has no percentage without an earlier month, or when the earlier month was zero", () => {
    expect(lastPeriodChange([{ label: "Nov", count: 5 }]).pct).toBeNull();
    expect(lastPeriodChange([{ label: "Oct", count: 0 }, { label: "Nov", count: 5 }]).pct).toBeNull();
  });
});

describe("attendanceChangePoints", () => {
  it("compares today with the average of the previous days that had attendance, in points", () => {
    const week = [{ count: 80 }, { count: 0 }, { count: 90 }, { count: 0 }, { count: 0 }, { count: 0 }, { count: 92 }];
    expect(attendanceChangePoints(92, week, 100)).toBe(7);
  });

  it("is null with no headcount, no earlier attendance, or none yet today", () => {
    expect(attendanceChangePoints(50, [{ count: 50 }], 100)).toBeNull();
    expect(attendanceChangePoints(50, [{ count: 10 }, { count: 50 }], 0)).toBeNull();
    expect(attendanceChangePoints(0, [{ count: 90 }, { count: 0 }], 100)).toBeNull();   // nobody in yet today
  });
});

describe("payrollSteps", () => {
  const states = (status: string, blocked = 0) => payrollSteps(status, blocked).map(step => step.state);

  it("marks the steps a cycle has passed as done and the next one as current", () => {
    expect(states("processing")).toEqual(["done", "done", "current", "pending", "pending"]);
    expect(states("payslips_generated")).toEqual(["done", "done", "done", "current", "pending"]);
    expect(states("paid")).toEqual(["done", "done", "done", "done", "done"]);
  });

  it("keeps employee data current while records are blocked, and nothing after it is done without a cycle", () => {
    expect(states("", 3)).toEqual(["current", "pending", "pending", "pending", "pending"]);
    expect(states("", 0)).toEqual(["done", "current", "pending", "pending", "pending"]);
    expect(states("cancelled", 0)).toEqual(["done", "current", "pending", "pending", "pending"]);
  });
});

describe("priorityItems", () => {
  it("puts blocking problems first, then approvals by size, and leaves out what is zero", () => {
    const items = priorityItems(queue({ leave_approvals: 14, expense_claims: 2, candidate_reviews: 5 }), overview({ payroll_blocked: 1 }));
    expect(items.map(item => item.key)).toEqual(["payroll", "leave", "expenses", "candidates"]);
    expect(items[1].href).toContain("type=leave");
  });

  it("adds document compliance below 100%, and is empty when nothing is waiting", () => {
    expect(priorityItems(queue(), overview({ payroll_blocked: 0, compliance_pct: 82 })).map(item => item.key)).toEqual(["documents"]);
    expect(priorityItems(queue(), overview({ payroll_blocked: 0 }))).toEqual([]);
    expect(priorityItems(null, null)).toEqual([]);
  });
});

describe("pipelineStages", () => {
  it("reads the five stages and shows zero for a funnel without them", () => {
    expect(pipelineStages(null).map(stage => stage.count)).toEqual([0, 0, 0, 0, 0]);
    const funnel = { interviews_scheduled: 0, interviewed: 0, selected: 0, details_submitted: 0, onboarded: 0, applications: 24, screening: 12, interview: 6, offer: 3, hired: 2 };
    expect(pipelineStages(funnel).map(stage => stage.count)).toEqual([24, 12, 6, 3, 2]);
  });
});

describe("upcomingEvents", () => {
  const base = { today: "2026-11-29", holidays: [], anniversaries: [], payroll: null };

  it("lists holidays, anniversaries and the pay date from today on, soonest first", () => {
    const events = upcomingEvents({
      ...base,
      holidays: [{ id: "1", name: "Christmas", date: "2026-12-25" }, { id: "0", name: "Past holiday", date: "2026-11-01" }],
      anniversaries: [{ employee_id: "E1", full_name: "Asha", anniversary_date: "2026-11-30", years_completed: 3 }],
      payroll: { cycle_label: "November 2026", pay_date: "2026-12-01", cycle_end: "2026-11-30", cycle_status: "processing" },
    });
    expect(events.map(event => event.key)).toEqual(["anniversary-E1", "payroll", "holiday-1"]);
  });

  it("leaves out the pay date of a cycle already paid, and keeps to the limit", () => {
    const paid = upcomingEvents({ ...base, payroll: { cycle_label: "Nov", pay_date: "2026-12-01", cycle_end: "", cycle_status: "paid" } });
    expect(paid).toEqual([]);
    const holidays = ["2026-12-01", "2026-12-02", "2026-12-03"].map((date, index) => ({ id: String(index), name: "H", date }));
    expect(upcomingEvents({ ...base, holidays }, 2)).toHaveLength(2);
  });
});

describe("localIsoDate", () => {
  it("uses the local calendar day", () => {
    expect(localIsoDate(new Date(2026, 0, 5, 0, 30))).toBe("2026-01-05");
  });
});
