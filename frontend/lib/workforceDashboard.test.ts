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
    expect(states("query_window_open")).toEqual(["done", "done", "done", "done", "current"]);
    expect(states("paid")).toEqual(["done", "done", "done", "done", "done"]);
  });

  it("keeps employee data current while records are blocked, and nothing after it is done without a cycle", () => {
    expect(states("", 3)).toEqual(["current", "pending", "pending", "pending", "pending"]);
    expect(states("", 0)).toEqual(["done", "current", "pending", "pending", "pending"]);
  });

  it("marks employee data as needing attention, not done, when records are blocked in a cycle past attendance", () => {
    expect(states("paid", 2)).toEqual(["attention", "done", "done", "done", "done"]);
    expect(states("processing", 2)).toEqual(["attention", "done", "current", "pending", "pending"]);
    expect(states("attendance_pending", 2)).toEqual(["current", "pending", "pending", "pending", "pending"]);
  });
});

describe("priorityItems", () => {
  it("puts blocking problems first, then approvals by size, attendance exceptions as information, and leaves out zeros", () => {
    const items = priorityItems(queue({ leave_approvals: 14, expense_claims: 2, candidate_reviews: 5 }), overview({ payroll_blocked: 1, attendance_exceptions_today: 30 }), "2026-12-01", "2026-11-29");
    expect(items.map(item => item.key)).toEqual(["payroll", "leave", "expenses", "exceptions", "candidates"]);
    expect(items[1].href).toContain("type=leave");
  });

  it("makes blocked payroll critical only within a week of the pay date", () => {
    const tone = (payDate: string) => priorityItems(queue(), overview({ payroll_blocked: 3 }), payDate, "2026-11-01")[0].tone;
    expect([tone("2026-11-05"), tone("2026-11-30"), tone("")]).toEqual(["crit", "warn", "warn"]);
  });

  it("adds exits, work from home, timesheets, Face ID and probations only when the viewer may act on them", () => {
    const keys = priorityItems(queue({ separation_pending: 2, wfh_pending: 1, timesheet_pending: 4, face_id_pending: 1, probation_due: 3 }), null).map(item => item.key);
    expect(keys).toEqual(["timesheets", "separations", "wfh", "probation", "face-id"]);
    expect(priorityItems(queue({ separation_pending: null, wfh_pending: null }), null)).toEqual([]);
  });

  it("makes an exit urgent when one ends within a week, and lists open settlements and probations with no period", () => {
    const items = priorityItems(queue({ separation_pending: 2, separation_due_soon: 1, settlement_pending: 1, probation_no_period: 4 }), null);
    expect(items.map(item => [item.key, item.tone])).toEqual([["separations", "crit"], ["settlements", "crit"], ["probation-no-period", "info"]]);
  });

  it("adds document compliance below 100% always last (it is a percentage, not a count), and is empty when nothing waits", () => {
    expect(priorityItems(queue({ candidate_reviews: 1 }), overview({ payroll_blocked: 0, compliance_pct: 2 })).map(item => item.key)).toEqual(["candidates", "documents"]);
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
      anniversaries: [{ key: "E1", full_name: "Asha", anniversary_date: "2026-11-30", years_completed: 3 }],
      payroll: { cycle_label: "November 2026", pay_date: "2026-12-01", cycle_status: "processing" },
    });
    expect(events.map(event => event.key)).toEqual(["anniversary-E1", "payroll", "holiday-1"]);
  });

  it("leaves out the pay date of a cycle already paid, and keeps to the limit", () => {
    const paid = upcomingEvents({ ...base, payroll: { cycle_label: "Nov", pay_date: "2026-12-01", cycle_status: "paid" } });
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

describe("birthday events", () => {
  const sources = (days_until: number, date_of_birth: string) => ({
    today: "2026-12-23", holidays: [], anniversaries: [], payroll: null,
    birthdays: [{ employee_id: "E1", full_name: "Asha Rao", date_of_birth, days_until }],
  });

  it("can be wished from a week before the day", () => {
    const [event] = upcomingEvents(sources(7, "1990-12-30"));
    expect(event.wish).toEqual({ employeeId: "E1", name: "Asha Rao" });
  });

  it("is a plain event further ahead", () => {
    const [event] = upcomingEvents(sources(9, "1990-01-01"));
    expect(event.wish).toBeUndefined();
    expect(event.date).toBe("2027-01-01");
  });
});
