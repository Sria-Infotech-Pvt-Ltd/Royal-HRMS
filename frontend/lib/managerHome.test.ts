import { describe, expect, it } from "vitest";
import type { ApprovalItem, ApprovalKind, DisplayStatus } from "@/app/dashboard/approvals/_data";
import { STATUS_TABS } from "@/app/dashboard/attendance/_components/attendanceView";
import type { KindCount } from "@/lib/approvalOverview";
import type { ManagerTeamAttendanceEntry } from "@/types/managerDashboard";
import { donutArcs, monthKey, pendingFor, teamApprovalRows, teamBreakdown, totalTeamPending, waitingThisMonth } from "./managerHome";

const entry = (
  status: ManagerTeamAttendanceEntry["status"], workMode: ManagerTeamAttendanceEntry["work_mode"] = "office",
): ManagerTeamAttendanceEntry => ({
  employee_id: "E", employee_name: "N", designation: "", clock_in: null, clock_out: null, status, work_mode: workMode,
});

const arcLength = (dash: string) => Number.parseFloat(dash);

describe("teamBreakdown", () => {
  it("splits today's team so every person is in exactly one group", () => {
    const breakdown = teamBreakdown([
      entry("present"), entry("late"), entry("half_day"), entry("incomplete"), entry("present", "wfh"), entry("on_leave"),
      entry("absent", null), entry("weekly_off"), entry("holiday"),
    ]);
    expect(breakdown).toEqual({ total: 9, present: 4, workFromHome: 1, onLeave: 1, absent: 1, weeklyOff: 1, holiday: 1 });
  });

  it("counts work from home only for people who came in", () => {
    expect(teamBreakdown([entry("late", "wfh"), entry("absent", "wfh"), entry("on_leave", "wfh")])).toMatchObject({ present: 0, workFromHome: 1, absent: 1, onLeave: 1 });
  });

  it("is all zeros for a manager with no direct reports", () => {
    expect(teamBreakdown([])).toMatchObject({ total: 0, present: 0, workFromHome: 0, onLeave: 0, absent: 0 });
  });
});

describe("donutArcs", () => {
  const circumference = 2 * Math.PI * 50;

  it("sizes each arc by its share, one after another", () => {
    const arcs = donutArcs(teamBreakdown([entry("present"), entry("present", "wfh"), entry("on_leave"), entry("absent")]), 50);
    const byKey = Object.fromEntries(arcs.map(arc => [arc.key, arc]));
    expect(arcLength(byKey.present.dash)).toBeCloseTo(circumference / 4);
    expect(arcLength(byKey.wfh.dash)).toBeCloseTo(circumference / 4);
    expect(byKey.leave.offset).toBeCloseTo(-circumference / 2);
    expect(byKey.absent.offset).toBeCloseTo(-circumference * 3 / 4);
  });

  it("fills the ring when nobody has clocked in, in a colour unlike the empty track", () => {
    const arcs = donutArcs(teamBreakdown([entry("absent", null), entry("absent", null), entry("absent", null)]), 50);
    const absent = arcs.find(arc => arc.key === "absent");
    expect(arcLength(absent?.dash ?? "0")).toBeCloseTo(circumference);
    expect(absent?.color).toBe("#DC2626");
  });

  it("adds up to the whole team, weekly offs and holidays included", () => {
    const arcs = donutArcs(teamBreakdown([entry("present"), entry("weekly_off"), entry("holiday"), entry("absent")]), 50);
    expect(arcs.reduce((sum, arc) => sum + arcLength(arc.dash), 0)).toBeCloseTo(circumference);
  });

  it("always lists Present, WFH, On Leave and Absent; Weekly Off and Holiday only when someone has them", () => {
    expect(donutArcs(teamBreakdown([entry("present")]), 50).map(arc => arc.key)).toEqual(["present", "wfh", "leave", "absent"]);
    expect(donutArcs(teamBreakdown([entry("weekly_off"), entry("holiday")]), 50).map(arc => arc.key))
      .toEqual(["present", "wfh", "leave", "absent", "weekly_off", "holiday"]);
  });

  it("links each status to the Attendance page's matching filter, and holidays (no such filter) nowhere", () => {
    const links = Object.fromEntries(donutArcs(teamBreakdown([entry("weekly_off"), entry("holiday")]), 50).map(arc => [arc.key, arc.href]));
    expect(links).toEqual({
      present: "/dashboard/attendance?status=present", wfh: "/dashboard/attendance?status=wfh",
      leave: "/dashboard/attendance?status=on_leave", absent: "/dashboard/attendance?status=absent",
      weekly_off: "/dashboard/attendance?status=weekly_off", holiday: null,
    });
  });

  it("links only to status filters the Attendance page has", () => {
    const filters: string[] = STATUS_TABS.map(tab => tab.key);
    const arcs = donutArcs(teamBreakdown([entry("weekly_off"), entry("holiday")]), 50);
    for (const arc of arcs) {
      if (arc.href) expect(filters).toContain(new URL(arc.href, "http://localhost").searchParams.get("status"));
    }
  });

  it("draws nothing for an empty team", () => {
    expect(donutArcs(teamBreakdown([]), 50).every(arc => arcLength(arc.dash) === 0)).toBe(true);
  });
});

const TEAM: KindCount[] = [
  { kind: "leave", pending: 3, needsMyAction: 3 },
  { kind: "expense", pending: 1, needsMyAction: 1 },
];

describe("team approvals", () => {
  it("lists only the workflows the manager may approve", () => {
    expect(teamApprovalRows(TEAM).map(row => [row.label, row.count, row.sub])).toEqual([
      ["Leave Requests", 3, "3 requests from your team"], ["Expense Requests", 1, "1 request from your team"],
    ]);
    expect(totalTeamPending(teamApprovalRows(TEAM))).toBe(4);
  });

  it("gives a dash (null) for a workflow the manager cannot approve", () => {
    expect(pendingFor(TEAM, "leave")).toBe(3);
    expect(pendingFor(TEAM, "wfh")).toBeNull();
  });
});

describe("waitingThisMonth", () => {
  const item = (kind: ApprovalKind, displayStatus: DisplayStatus, submittedAt: string): ApprovalItem => ({
    key: `${kind}:${submittedAt}`, kind, id: "1", employeeName: "A", employeeCode: "E", status: displayStatus, displayStatus,
    submittedAt, detailPrimary: "", detailSecondary: "", canAction: true, raw: {} as ApprovalItem["raw"],
  });

  it("counts only what is still waiting and was submitted this month", () => {
    const counts = waitingThisMonth(
      [item("leave", "pending", "2026-11-02T10:00:00Z"), item("leave", "pending", "2026-10-30T10:00:00Z"), item("leave", "approved", "2026-11-03T10:00:00Z"), item("wfh", "pending", "2026-11-04T10:00:00Z")],
      new Date("2026-11-05T12:00:00Z"),
    );
    expect(counts.leave).toBe(1);
    expect(counts.wfh).toBe(1);
    expect(counts.expense).toBe(0);
  });
});

describe("manager dashboard links", () => {
  it("opens each pending row on its own workflow's Team Approvals tab", () => {
    expect(teamApprovalRows(TEAM).map(row => row.href)).toEqual([
      "/dashboard/approvals?section=approvals&type=leave&status=pending",
      "/dashboard/approvals?section=approvals&type=expense&status=pending",
    ]);
  });

  it("gives this month as YYYY-MM in the viewer's calendar, or null before the clock is read", () => {
    expect(monthKey(new Date(2026, 0, 31, 23, 30))).toBe("2026-01");
    expect(monthKey(new Date(2026, 11, 1))).toBe("2026-12");
    expect(monthKey(null)).toBeNull();
  });
});
