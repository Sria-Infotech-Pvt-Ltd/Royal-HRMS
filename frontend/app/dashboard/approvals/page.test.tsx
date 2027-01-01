// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

// The REAL page (tab bar, link handling); the permission lookups and every tab's content are stubs.
let query = "";
let permissions: Set<string>;
let user: { can_manage_team: boolean; is_superuser: boolean } | null;

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(query) }));
vi.mock("@/hooks/usePermission", () => ({
  usePermission: (code: string) => permissions.has(code),
  useAnyPermission: (...codes: string[]) => codes.some(code => permissions.has(code)),
}));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => user }));
// The attendance sign-offs assigned to this person (the page asks only when their seat does not already give the tab).
let assignedSignoffs: unknown[];
const fetchedUrls: (string | null)[] = [];
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => { fetchedUrls.push(url); return { data: url ? assignedSignoffs : null, loading: false, error: null, refetch: () => {} }; },
}));
vi.mock("./_components/TeamApprovalsSection", () => ({
  default: (props: { initialFilters?: object }) => <div>team-approvals-content {JSON.stringify(props.initialFilters ?? {})}</div>,
}));
vi.mock("@/app/dashboard/position-changes/_components/PositionChangeWorkspace", () => ({ default: () => <div>position-changes-content</div> }));
vi.mock("@/app/dashboard/performance/_components/ApproverWorkspace", () => ({ default: () => <div>appraisals-content</div> }));
vi.mock("./_components/AttendanceApprovalTab", () => ({ default: () => <div>attendance-content</div> }));
vi.mock("./_components/FaceRegistrationApprovalsTab", () => ({ default: () => <div>face-content</div> }));
vi.mock("./_components/PersonnelActionsTab", () => ({ default: () => <div>personnel-content</div> }));
vi.mock("./_components/TimesheetApprovalsTab", () => ({ default: () => <div>timesheets-content</div> }));
// The stub's button stands in for a request-type row (here Work from home) opening Team Approvals on its tab.
vi.mock("./_components/MyApprovalsOverview", () => ({
  default: (props: { onOpen: (section: string, filters?: object) => void }) => (
    <div>overview-content<button type="button" onClick={() => props.onOpen("approvals", { type: "wfh" })}>open-wfh-row</button></div>
  ),
}));

import ApprovalsPage from "./page";

beforeEach(() => {
  query = ""; permissions = new Set(); user = { can_manage_team: false, is_superuser: false };
  assignedSignoffs = []; fetchedUrls.length = 0;
});
afterEach(() => cleanup());

describe("Approvals page: opening a tab from a link", () => {
  it("opens on My Approvals by default", () => {
    permissions = new Set(["timesheet.approve"]);
    render(<ApprovalsPage />);
    expect(screen.getByText("overview-content")).toBeTruthy();
    expect(screen.queryByText("timesheets-content")).toBeNull();
  });

  it("?section=timesheets opens the Timesheets tab for someone who can approve timesheets (a bell notice's link)", () => {
    query = "section=timesheets";
    permissions = new Set(["timesheet.approve"]);
    render(<ApprovalsPage />);
    expect(screen.getByText("timesheets-content")).toBeTruthy();
    expect(screen.queryByText("overview-content")).toBeNull();
    expect(screen.getByRole("button", { name: /Timesheets/ }).className).toContain("active");
  });

  it("works for an assigned manager with no approval permission, and for a superuser", () => {
    query = "section=timesheets";
    user = { can_manage_team: true, is_superuser: false };
    const { unmount } = render(<ApprovalsPage />);
    expect(screen.getByText("timesheets-content")).toBeTruthy();
    unmount();
    user = { can_manage_team: false, is_superuser: true };
    render(<ApprovalsPage />);
    expect(screen.getByText("timesheets-content")).toBeTruthy();
  });

  it("does not open a tab the person does not have: they stay on My Approvals", () => {
    query = "section=timesheets";
    permissions = new Set(["facial_recognition.approve"]);
    render(<ApprovalsPage />);
    expect(screen.queryByText("timesheets-content")).toBeNull();
    expect(screen.getByText("overview-content")).toBeTruthy();
  });

  it("ignores an unknown section name", () => {
    query = "section=nonsense";
    permissions = new Set(["timesheet.approve"]);
    render(<ApprovalsPage />);
    expect(screen.getByText("overview-content")).toBeTruthy();
  });

  it("a chart link opens Team Approvals on the asked-for type, status and month (the dashboard's Rejected bar)", () => {
    query = "section=approvals&type=leave&status=rejected&month=2026-11";
    permissions = new Set(["leave.approve"]);
    render(<ApprovalsPage />);
    expect(screen.getByText(/team-approvals-content/)).toBeTruthy();
    expect(screen.queryByText("overview-content")).toBeNull();
    expect(screen.getByText(/team-approvals-content/).textContent).toContain(
      JSON.stringify({ type: "leave", status: "rejected", dateFrom: "2026-11-01", dateTo: "2026-11-30" }),
    );
  });

  it("a superuser reaches it too", () => {
    query = "section=approvals&type=leave&status=rejected";
    user = { can_manage_team: false, is_superuser: true };
    permissions = new Set(["leave.approve"]);
    render(<ApprovalsPage />);
    expect(screen.getByText(/team-approvals-content/).textContent).toContain('"status":"rejected"');
  });
});

describe("Inbox: approvals that used to have a page of their own", () => {
  it.each([
    ["position_changes", "position-changes-content", "employees.view", /Position Changes/],
    ["appraisals", "appraisals-content", "payroll.committee_approve", /Appraisals & Increments/],
  ])("opens %s from its link for the people that workflow admits", (section, content, permission, tabName) => {
    query = `section=${section}`;
    permissions = new Set([permission]);
    render(<ApprovalsPage />);
    expect(screen.getByText(content)).toBeTruthy();
    expect(screen.getByRole("button", { name: tabName }).className).toContain("active");
  });

  it("shows neither to somebody who only approves leave", () => {
    query = "section=position_changes";
    permissions = new Set(["leave.approve"]);
    render(<ApprovalsPage />);
    expect(screen.queryByText("position-changes-content")).toBeNull();
    expect(screen.queryByRole("button", { name: /Position Changes|Appraisals & Increments/ })).toBeNull();
    expect(screen.getByText("overview-content")).toBeTruthy();
  });
});

describe("Approvals page: opening a request type from My Approvals", () => {
  it("a request-type row opens Team Approvals straight on that type's tab (Work from home)", () => {
    permissions = new Set(["leave.approve"]);
    render(<ApprovalsPage />);
    fireEvent.click(screen.getByRole("button", { name: "open-wfh-row" }));
    expect(screen.queryByText("overview-content")).toBeNull();
    expect(screen.getByText(/team-approvals-content/).textContent).toContain(JSON.stringify({ type: "wfh" }));
    expect(screen.getByRole("button", { name: /Team Approvals/ }).className).toContain("active");
  });

  it("wins over a link's filters, and the Team Approvals tab itself still opens on the link's (or All Requests)", () => {
    query = "section=approvals&type=leave&status=rejected";
    permissions = new Set(["leave.approve"]);
    render(<ApprovalsPage />);
    fireEvent.click(screen.getByRole("button", { name: /My Approvals/ }));
    fireEvent.click(screen.getByRole("button", { name: "open-wfh-row" }));
    expect(screen.getByText(/team-approvals-content/).textContent).toContain(JSON.stringify({ type: "wfh" }));
    fireEvent.click(screen.getByRole("button", { name: /My Approvals/ }));
    fireEvent.click(screen.getByRole("button", { name: /Team Approvals/ }));
    expect(screen.getByText(/team-approvals-content/).textContent).toContain('"type":"leave"');
  });
});

describe("Approvals page: payroll attendance sign-off", () => {
  it("a reporting manager without a team-manager seat gets the tab when a cycle is waiting on them (the email and bell link)", () => {
    query = "section=attendance";
    permissions = new Set(["leave.approve"]);
    assignedSignoffs = [{ id: "cycle-1" }];
    render(<ApprovalsPage />);
    expect(screen.getByText("attendance-content")).toBeTruthy();
    expect(fetchedUrls).toContain("/payroll/cycles/pending-approval/");
  });

  it("nothing assigned and no team-manager seat: no tab, the link stays on My Approvals", () => {
    query = "section=attendance";
    permissions = new Set(["leave.approve"]);
    render(<ApprovalsPage />);
    expect(screen.queryByText("attendance-content")).toBeNull();
    expect(screen.getByText("overview-content")).toBeTruthy();
  });

  it("a team-manager seat has the tab without asking the server", () => {
    query = "section=attendance";
    user = { can_manage_team: true, is_superuser: false };
    render(<ApprovalsPage />);
    expect(screen.getByText("attendance-content")).toBeTruthy();
    expect(fetchedUrls.every(url => url === null)).toBe(true);
  });
});
