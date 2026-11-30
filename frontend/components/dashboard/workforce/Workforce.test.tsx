// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

const push = vi.hoisted(() => vi.fn());
const granted = vi.hoisted(() => ({ codes: new Set<string>() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/hooks/usePermission", () => ({
  usePermission: (code: string) => granted.codes.has(code),
  useAnyPermission: (...codes: string[]) => codes.some(code => granted.codes.has(code)),
}));

import DashboardHero from "./DashboardHero";
import QuickActionsCard from "./QuickActionsCard";
import PriorityInboxCard from "./PriorityInboxCard";
import { OPEN_ASSISTANT_EVENT } from "@/lib/assistantEvents";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import type { DashboardOverview } from "@/types/dashboard";

beforeEach(() => { push.mockReset(); granted.codes = new Set(); });
afterEach(cleanup);

const heroProps = { dateLabel: "Sunday, 29 November", greeting: "Good morning, Asha. ", isExporting: false, onReviewPriorities: vi.fn(), onExport: vi.fn() };

describe("the banner", () => {
  it("greets the viewer, shows the AIRA areas, and Ask AIRA opens the assistant", () => {
    const opened = vi.fn();
    window.addEventListener(OPEN_ASSISTANT_EVENT, opened);
    render(<DashboardHero {...heroProps} canExport />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Workforce dashboard");
    expect(screen.getByText(/Good morning, Asha\./)).toBeTruthy();
    expect(document.querySelector(".wfx-hero-areas")?.textContent).toBe("HRPeopleOperationsWorkplace");
    fireEvent.click(screen.getByRole("button", { name: "Ask AIRA" }));
    expect(opened).toHaveBeenCalledTimes(1);
    window.removeEventListener(OPEN_ASSISTANT_EVENT, opened);
  });

  it("offers Export report only to people allowed to export", () => {
    render(<DashboardHero {...heroProps} canExport={false} />);
    expect(screen.queryByRole("button", { name: "Export report" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Review priorities/ }));
    expect(heroProps.onReviewPriorities).toHaveBeenCalled();
  });
});

describe("quick actions", () => {
  const labels = () => within(screen.getByRole("region", { name: "Quick actions" })).getAllByRole("button").map(button => button.textContent);

  it("shows only what the viewer may do (Apply leave is for everyone)", () => {
    render(<QuickActionsCard canExport={false} isExporting={false} onExport={vi.fn()} />);
    expect(labels()).toEqual(["Apply leave"]);
  });

  it("shows the HR shortcuts to someone holding the permissions, and each opens its page", () => {
    granted.codes = new Set(["employees.create", "employees.view", "payroll.view", "leave.approve"]);
    render(<QuickActionsCard canExport isExporting={false} onExport={vi.fn()} />);
    expect(labels()).toEqual(["Add employee", "Approve requests", "Payroll", "Employee directory", "Apply leave", "Export workforce report"]);
    fireEvent.click(screen.getByRole("button", { name: "Add employee" }));
    expect(push).toHaveBeenCalledWith("/dashboard/employees?action=hire");
  });

  it("says Run payroll only to someone who can process payroll, and shows Approvals for every approval permission", () => {
    granted.codes = new Set(["payroll.view", "payroll.edit", "timesheet.approve"]);
    render(<QuickActionsCard canExport={false} isExporting={false} onExport={vi.fn()} />);
    expect(labels()).toEqual(["Approve requests", "Run payroll", "Apply leave"]);
  });
});

describe("priority inbox", () => {
  const fetchState = <T,>(data: T | null) => ({ data, loading: false, error: null, status: null, refetch: vi.fn() });
  const overview = {
    total_headcount: 10, new_this_month: 0, present_today: 8, attendance_pct: 80, payroll_ready: 9, payroll_total: 10, payroll_blocked: 1,
    onboarding_in_progress: 0, joining_this_week: 0, attendance_exceptions_today: 0, open_requests: 4, compliance_pct: 100, weekly_attendance: [],
  } satisfies DashboardOverview;

  it("lists the waiting work, most urgent first, as links to where it is done", () => {
    const data = { actionQueue: fetchState({ total_pending: 4, candidate_reviews: 0, leave_approvals: 4, attendance_corrections: 0, expense_claims: 0, onboarding_reviews: 0, separation_requests: 0 }), payroll: fetchState(null) } as unknown as WorkforceDashboardData;   // only these two are read
    render(<PriorityInboxCard overview={overview} overviewLoading={false} data={data} />);
    const links = within(screen.getByRole("region", { name: "Priority inbox" })).getAllByRole("link");
    // No pay date known: blocked payroll is a warning, still listed first by size among the warnings.
    expect(links.map(link => link.textContent)).toEqual(["4 leave requests pending approval", "1 payroll records blocked"]);
    expect(links[1].getAttribute("href")).toBe("/dashboard/payroll");
  });
});

describe("a KPI card", () => {
  it("opens its page from the card, and explains the number from a separate i button that Escape closes", async () => {
    const { default: KpiTile } = await import("./KpiTile");
    const onOpen = vi.fn();
    render(<KpiTile label="Open positions" value="8" icon={null} tone="warn" change={null} sub="2 interviewing" tooltip="Published job openings." loading={false} isUnavailable={false} onOpen={onOpen} />);
    const info = screen.getByRole("button", { name: "How Open positions is calculated" });
    expect(screen.getByRole("tooltip").textContent).toBe("Published job openings.");
    fireEvent.click(info);
    expect(info.getAttribute("aria-expanded")).toBe("true");
    expect(onOpen).not.toHaveBeenCalled();
    fireEvent.keyDown(info, { key: "Escape" });
    expect(info.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: /Open positions\s*8/ }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it("closes a tooltip opened by hovering when Escape is pressed anywhere, and it stays closed", async () => {
    const { default: KpiTile } = await import("./KpiTile");
    render(<KpiTile label="Attendance today" value="92%" icon={null} tone="ok" change={null} sub="" tooltip="x" loading={false} isUnavailable={false} onOpen={vi.fn()} />);
    const info = screen.getByRole("button", { name: "How Attendance today is calculated" });
    fireEvent.mouseEnter(info);
    expect(info.getAttribute("aria-expanded")).toBe("true");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(info.getAttribute("aria-expanded")).toBe("false");
  });

  it("stays open on a tap or mouse click instead of opening and closing again", async () => {
    const { default: KpiTile } = await import("./KpiTile");
    render(<KpiTile label="Open positions" value="8" icon={null} tone="warn" change={null} sub="" tooltip="x" loading={false} isUnavailable={false} onOpen={vi.fn()} />);
    const info = screen.getByRole("button", { name: "How Open positions is calculated" });
    fireEvent.focus(info);
    fireEvent.click(info, { detail: 1 });
    expect(info.getAttribute("aria-expanded")).toBe("true");
  });

  it("shows a dash, announced as not available, when the figure cannot be shown", async () => {
    const { default: KpiTile } = await import("./KpiTile");
    render(<KpiTile label="Open positions" value="0" icon={null} tone="warn" change={null} sub="" tooltip="x" loading={false} isUnavailable onOpen={vi.fn()} />);
    expect(screen.getByText("Not available")).toBeTruthy();
  });
});
