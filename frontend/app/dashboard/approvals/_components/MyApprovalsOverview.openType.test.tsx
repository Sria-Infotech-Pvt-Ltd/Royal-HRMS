// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import MyApprovalsOverview from "./MyApprovalsOverview";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/dashboard/approvals" }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({ data: null, loading: false, error: null, refetch: vi.fn() }),
}));
vi.mock("@/hooks/useApprovalOverview", () => ({
  useApprovalOverview: () => ({
    team: [
      { kind: "leave", pending: 1, needsMyAction: 1 },
      { kind: "wfh", pending: 2, needsMyAction: 1 },
      { kind: "expense", pending: 0, needsMyAction: 0 },
      { kind: "attendance_correction", pending: 3, needsMyAction: 0 },
      { kind: "separation", pending: 1, needsMyAction: 1 },
    ],
    items: [], faceVisible: 0, faceAssignedToMe: 0, isLoading: false,
  }),
}));
vi.mock("@/hooks/useTimesheetQueue", () => ({ useTimesheetPending: () => 0 }));
vi.mock("@/lib/clientApi", () => ({ default: { patch: vi.fn() } }));

const base = { canApprove: true, canApproveAttendance: false, canApproveTimesheets: false, canSeePersonnel: false, canApproveFace: false };

const ROWS = [
  { label: "Leave", type: "leave" },
  { label: "Work from home", type: "wfh" },
  { label: "Expenses", type: "expense" },
  { label: "Attendance regularization", type: "attendance_correction" },
  { label: "Separation & Exit", type: "separation" },
] as const;

afterEach(() => { cleanup(); window.localStorage.clear(); });

describe("My Approvals overview: each request type opens its own Team Approvals tab", () => {
  it.each(ROWS)("the $label card opens Team Approvals on the $type tab", ({ label, type }) => {
    const onOpen = vi.fn();
    render(<MyApprovalsOverview {...base} onOpen={onOpen} />);
    const card = screen.getByRole("heading", { name: label }).closest("article");
    if (!card) throw new Error(`no card for ${label}`);
    fireEvent.click(within(card).getByRole("button", { name: "Open" }));
    expect(onOpen).toHaveBeenCalledWith("approvals", { type });
  });

  it("the list layout does the same (Work from home opens the Work From Home tab)", () => {
    const onOpen = vi.fn();
    render(<MyApprovalsOverview {...base} onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("button", { name: /List/ }));
    const line = screen.getByText("Work from home").closest(".ap-line");
    if (!(line instanceof HTMLElement)) throw new Error("no Work from home line");
    fireEvent.click(within(line).getByRole("button", { name: "Open" }));
    expect(onOpen).toHaveBeenCalledWith("approvals", { type: "wfh" });
  });
});
