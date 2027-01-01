// @vitest-environment jsdom
// A payroll cycle waiting on a manager's attendance sign-off must show on My Approvals as payroll work for that manager, with
// counts; it used to say only "Counts are shown inside the tab", so managers could not tell a payroll was waiting on them.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import MyApprovalsOverview from "./MyApprovalsOverview";

const urls: (string | null)[] = [];
let signoffCycles: unknown = null;
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/dashboard/approvals" }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    urls.push(url);
    return { data: url === API.payroll.pendingApprovalCycles ? signoffCycles : null, loading: false, error: null, refetch: vi.fn() };
  },
}));
vi.mock("@/hooks/useApprovalOverview", () => ({
  useApprovalOverview: () => ({ team: [], items: [], faceVisible: 0, faceAssignedToMe: 0, isLoading: false }),
}));
vi.mock("@/hooks/useTimesheetQueue", () => ({ useTimesheetPending: () => null }));
vi.mock("@/lib/clientApi", () => ({ default: { patch: vi.fn() } }));

const base = { canApprove: false, canApproveTimesheets: false, canSeePersonnel: false, canApproveFace: false, onOpen: vi.fn() };

function signoffCard(): HTMLElement {
  const card = screen.getByRole("heading", { name: "Payroll attendance sign-off" }).closest("article");
  if (!(card instanceof HTMLElement)) throw new Error("no payroll sign-off card");
  return card;
}

afterEach(() => { cleanup(); urls.length = 0; signoffCycles = null; });

describe("My Approvals overview: payroll attendance sign-off", () => {
  it("counts the cycles waiting and the ones that need this person, and flags the card", () => {
    signoffCycles = [{ id: "cycle-1", awaits_me: true }, { id: "cycle-2", awaits_me: false }];
    render(<MyApprovalsOverview {...base} canApproveAttendance />);
    const card = signoffCard();
    expect(within(card).getByText("Needs you")).toBeTruthy();
    expect(card.querySelector(".ap-counts")?.textContent).toBe("2Waiting1For me to act on");
  });

  it("adds the sign-offs that need this person to the Needs your action total", () => {
    signoffCycles = [{ id: "cycle-1", awaits_me: true }];
    render(<MyApprovalsOverview {...base} canApproveAttendance />);
    const tile = screen.getByText("Needs your action").closest(".ap-tile");
    expect(tile?.textContent).toContain("1");
  });

  it("opens the Attendance Approval tab", () => {
    signoffCycles = [{ id: "cycle-1", awaits_me: true }];
    const onOpen = vi.fn();
    render(<MyApprovalsOverview {...base} canApproveAttendance onOpen={onOpen} />);
    fireEvent.click(within(signoffCard()).getByRole("button", { name: "Open" }));
    expect(onOpen).toHaveBeenCalledWith("attendance", undefined);
  });

  it("says the counts are inside the tab when the list could not be read, rather than showing zero", () => {
    signoffCycles = null;
    render(<MyApprovalsOverview {...base} canApproveAttendance />);
    expect(within(signoffCard()).getByText("Counts are shown inside the tab.")).toBeTruthy();
  });

  it("asks for nothing, and shows no card, for someone without attendance sign-off", () => {
    render(<MyApprovalsOverview {...base} canApproveAttendance={false} />);
    expect(screen.queryByRole("heading", { name: "Payroll attendance sign-off" })).toBeNull();
    expect(urls).not.toContain(API.payroll.pendingApprovalCycles);
  });
});
