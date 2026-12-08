// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { ApprovalStage, SeparationRequest } from "@/types/separation";

// ✓ / ✗ on a Separation row decide the stage waiting on this person, in place. They used to only open the separation's page.
const post = vi.fn();
const push = vi.fn();
let separations: SeparationRequest[];

vi.mock("@/hooks/usePermission", () => ({ usePermission: () => false }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => ({
    data: url?.startsWith(API.separation.list) ? { results: separations, count: separations.length } : null,
    loading: false, error: null, status: null, refetch: () => {},
  }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: () => {} }) }));
vi.mock("@/components/DialogProvider", () => ({ confirmDialog: async () => false }));
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args), patch: vi.fn(), put: vi.fn() } }));

import TeamApprovalsSection from "./TeamApprovalsSection";

function stage(overrides: Partial<ApprovalStage>): ApprovalStage {
  return {
    id: "stage-1", stage: "manager", stage_display: "Manager Approval", sequence: 1, status: "pending", status_display: "Pending",
    approver_name: "", remarks: "", actioned_at: null, can_action: false, ...overrides,
  };
}

function separation(approvalStages: ApprovalStage[]): SeparationRequest {
  return {
    id: "sep-1", request_ref: "SEP-1", is_stale: false, separation_type: "termination", separation_type_display: "Termination",
    reason: "personal", reason_display: "Personal Reason", reason_note: "", request_date: "2026-12-04",
    proposed_last_working_day: "2026-12-08", notice_period_days: 0, comments: "", status: "pending", status_display: "Manager Review",
    employee_name: "Test Leaver", employee_code: "EMP00001", employee_department: "", employee_designation: "", reporting_manager: null,
    document_url: null, created_by_name: "", approval_stages: approvalStages, can_approve: approvalStages.some(s => s.can_action),
    can_cancel: false, can_edit: false, can_delete: false, is_own: false, created_at: "2026-12-04T09:00:00Z",
  };
}

function openOnSeparations() {
  render(<TeamApprovalsSection initialFilters={{ type: "separation" }} />);
}

beforeEach(() => {
  post.mockReset().mockResolvedValue({ data: {} });
  push.mockReset();
  separations = [separation([stage({ id: "stage-1", can_action: true }), stage({ id: "stage-2", stage: "hr", sequence: 2 })])];
});
afterEach(() => cleanup());

describe("Team Approvals: approving a separation from the list", () => {
  it("✓ opens the Approve dialog and approves the stage waiting on this person, without leaving the list", async () => {
    openOnSeparations();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const dialog = document.querySelector(".modal");
    if (!(dialog instanceof HTMLElement)) throw new Error("no dialog");
    expect(dialog.textContent).toContain("Test Leaver");
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Handover agreed." } });
    fireEvent.click(within(dialog).getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(post).toHaveBeenCalledWith(
      API.separation.stageAction("sep-1", "stage-1"), { action: "approve", remarks: "Handover agreed." },
    ));
    expect(push).not.toHaveBeenCalled();
    await waitFor(() => expect(document.querySelector(".modal")).toBeNull());
  });

  it("✗ needs a reason before it rejects", async () => {
    openOnSeparations();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    const dialog = document.querySelector(".modal");
    if (!(dialog instanceof HTMLElement)) throw new Error("no dialog");
    const confirm = within(dialog).getByRole("button", { name: /Reject/ });
    expect(confirm.hasAttribute("disabled")).toBe(true);
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Notice period not served." } });
    fireEvent.click(confirm);
    await waitFor(() => expect(post).toHaveBeenCalledWith(
      API.separation.stageAction("sep-1", "stage-1"), { action: "reject", remarks: "Notice period not served." },
    ));
  });

  it("decides the later stage when the earlier one is done (HR after the manager)", async () => {
    separations = [separation([
      stage({ id: "stage-1", status: "approved", status_display: "Approved" }), stage({ id: "stage-2", stage: "hr", sequence: 2, can_action: true }),
    ])];
    openOnSeparations();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const dialog = document.querySelector(".modal");
    if (!(dialog instanceof HTMLElement)) throw new Error("no dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(post).toHaveBeenCalledWith(API.separation.stageAction("sep-1", "stage-2"), { action: "approve", remarks: "" }));
  });

  it("keeps the buttons disabled when no stage is this person's", () => {
    separations = [separation([stage({ id: "stage-1", can_action: false })])];
    openOnSeparations();
    expect(screen.getByRole("button", { name: "Approve" }).hasAttribute("disabled")).toBe(true);
    expect(screen.getByRole("button", { name: "Reject" }).hasAttribute("disabled")).toBe(true);
  });
});
