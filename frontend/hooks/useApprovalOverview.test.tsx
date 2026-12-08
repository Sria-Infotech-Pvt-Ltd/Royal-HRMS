import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

// Each workflow list is requested only when the person may approve it; the corrections list needs attendance.view.
let allowed: Set<string>;
let requested: string[];
let user: { can_manage_team: boolean } | null;
// What the separation team queue answers (null: nothing loaded).
let separationRows: { id: string; is_own: boolean }[] | null;

vi.mock("@/hooks/usePermission", () => ({ usePermission: (code: string) => allowed.has(code) }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => user }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    if (url) requested.push(url);
    const isSeparation = url?.startsWith("/separation/requests/") ?? false;
    const data = isSeparation && separationRows ? { results: separationRows.map(separationRow), count: separationRows.length } : null;
    return { data, loading: false, error: null, status: null, refetch: () => {} };
  },
}));

function separationRow({ id, is_own }: { id: string; is_own: boolean }) {
  return {
    id, is_own, employee_name: "Test Leaver", employee_code: "EMP1", employee_department: "", status: "pending",
    created_at: "2026-12-04T09:00:00Z", separation_type_display: "Resignation", proposed_last_working_day: "2026-12-31",
    reason_display: "", can_approve: false, approval_stages: [],
  };
}

import { useApprovalOverview } from "./useApprovalOverview";

function Probe({ includeTeam }: { includeTeam: boolean }) {
  const overview = useApprovalOverview({ includeTeam, includeFace: false });
  return <span>{overview.team.map(count => count.kind).join(",")}</span>;
}
const run = (includeTeam = true) => renderToStaticMarkup(<Probe includeTeam={includeTeam} />);
const corrections = () => requested.some(url => url.startsWith("/attendance/corrections/"));

beforeEach(() => {
  requested = [];
  allowed = new Set();
  user = { can_manage_team: false };
  separationRows = null;
});

describe("useApprovalOverview corrections gate", () => {
  it("does not request attendance corrections without attendance.view", () => {
    allowed = new Set(["leave.approve"]);
    run();
    expect(corrections()).toBe(false);
  });

  it("attendance.create alone no longer opens the corrections request", () => {
    allowed = new Set(["attendance.create"]);
    run();
    expect(corrections()).toBe(false);
  });

  it("requests attendance corrections with attendance.view", () => {
    allowed = new Set(["attendance.view"]);
    expect(run()).toContain("attendance_correction");
    expect(corrections()).toBe(true);
  });

  it("requests nothing at all when the team section is switched off", () => {
    allowed = new Set(["attendance.view", "leave.approve", "wfh.approve", "expenses.approve", "separation.approve"]);
    run(false);
    expect(requested).toEqual([]);
  });

  it("only lists the workflows the person may approve", () => {
    allowed = new Set(["leave.approve"]);
    expect(run()).toBe("<span>leave</span>");
  });
});

describe("useApprovalOverview: Separation & Exit", () => {
  const separationAsked = () => requested.some(url => url.startsWith("/separation/requests/?scope=team"));

  it("shows for HR (separation.approve)", () => {
    allowed = new Set(["separation.approve"]);
    expect(run()).toBe("<span>separation</span>");
  });

  it("shows for a manager without separation.approve: they are the first approver of their team's separations", () => {
    allowed = new Set(["leave.approve"]);
    user = { can_manage_team: true };
    expect(run()).toBe("<span>leave,separation</span>");
    expect(separationAsked()).toBe(true);
  });

  it("shows for anyone the queue names as a stage's approver, and counts the request as waiting", () => {
    allowed = new Set(["leave.approve"]);
    separationRows = [{ id: "sep-1", is_own: false }];
    expect(run()).toBe("<span>leave,separation</span>");
  });

  it("never counts the person's own separation as waiting for them", () => {
    allowed = new Set(["leave.approve"]);
    separationRows = [{ id: "own", is_own: true }];
    expect(run()).toBe("<span>leave</span>");
  });
});
