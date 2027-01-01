// @vitest-environment jsdom
// "Position & reporting" on an employee who is already working here: HR sees it, edits it and is told that it was saved.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApproverAssignments } from "@/types/approvers";

const save = vi.hoisted(() => vi.fn());
const showToast = vi.hoisted(() => vi.fn());
let state: { assignments: ApproverAssignments | null; error: string | null; saveError: string | null };
let canRaise = true;

vi.mock("@/hooks/useApproverAssignments", () => ({ useApproverAssignments: () => ({ ...state, loading: false, saving: false, fieldErrors: {}, save }) }));
vi.mock("@/hooks/usePositionChangeState", () => ({ usePositionChangeState: () => ({ data: { can_raise: canRaise }, refetchQuietly: vi.fn() }) }));
vi.mock("@/components/positionChange/ChangePositionButton", () => ({ default: () => <button type="button">Change position</button> }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/hooks/useApproverChoices", () => ({
  useApproverChoices: () => ({ dottedLine: [], hrPartners: [], failed: false, rule: { l1: "", l2: "", l1_kind: "reporting_manager", l2_kind: "next_manager" }, lists: { dottedLine: { loading: false, error: null }, hrPartners: { loading: false, error: null } } }),
}));

import ApprovalAssignmentsSection from "./ApprovalAssignmentsSection";

const manager = { id: "m-1", full_name: "Vikram Rao", role: "Team Lead" };
const dotted = { id: "d-1", full_name: "Ravi Teja", role: "Architect" };
const NOBODY_ABOVE = "Nobody is placed further up in the organisation chart, so the first approval is the final one.";
const assignments = (canEdit = true): ApproverAssignments => ({
  employee: { id: "u-1", employee_id: "9000001", full_name: "Asha Rao" }, can_edit: canEdit,
  dotted_line_manager: { assigned: dotted }, hr_approver: { assigned: null }, rule: { l1: "", l2: "", l1_kind: "reporting_manager", l2_kind: "next_manager" },
  automatic: { reporting_manager: { user: manager, message: "" }, l1: { user: dotted, message: "" }, l2: { user: null, message: NOBODY_ABOVE } },
  chain: {
    workflow: "leave", reporting_manager: manager, dotted_line_manager: dotted, warnings: [], blocking: [], can_submit: true,
    stages: [
      { stage: "l1", label: "L1 approver", status: "assigned", user: dotted, note: "", approver_role: "dotted_line_manager" },
      { stage: "l2", label: "L2 approver", status: "missing", user: null, note: NOBODY_ABOVE },
    ],
  },
});
const show = (onSaved = vi.fn()) => { render(<ApprovalAssignmentsSection employeeCode="9000001" position="Developer" department="Engineering" onSaved={onSaved} />); return onSaved; };

beforeEach(() => { state = { assignments: assignments(), error: null, saveError: null }; canRaise = true; save.mockReset(); showToast.mockReset(); });
afterEach(() => cleanup());

describe("Position & reporting", () => {
  it("shows both managers and both approvers, says why L2 is missing, and leaves position and department to the card above", () => {
    show();
    for (const text of ["Vikram Rao — Team Lead", "Dotted-line manager", "L1 approver", "L2 approver", NOBODY_ABOVE]) expect(screen.getByText(text)).toBeTruthy();
    expect(screen.getAllByText("Ravi Teja — Architect")).toHaveLength(2);   // dotted-line manager and L1
    for (const text of ["Position", "Department", "Developer", "Engineering"]) expect(screen.queryByText(text)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Edit/ }));
    expect(screen.getByText("Developer · Engineering")).toBeTruthy();   // with the button that changes it
  });

  it("saves the reporting line, says so and refreshes the panel", async () => {
    save.mockResolvedValue(true);
    const onSaved = show();
    fireEvent.click(screen.getByRole("button", { name: /Edit/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(save).toHaveBeenCalledWith({ dotted_line_manager_id: "d-1", hr_id: "" });
    expect(showToast).toHaveBeenCalledWith("Employee details updated successfully.", "success");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("stays open when the save is refused", async () => {
    save.mockResolvedValue(false);
    const onSaved = show();
    fireEvent.click(screen.getByRole("button", { name: /Edit/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
    expect(showToast).not.toHaveBeenCalled();
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("offers a position change only to whoever may ask for one", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Edit/ }));
    expect(screen.getByRole("button", { name: "Change position" })).toBeTruthy();
    cleanup();
    canRaise = false;
    show();
    fireEvent.click(screen.getByRole("button", { name: /Edit/ }));
    expect(screen.queryByRole("button", { name: "Change position" })).toBeNull();
  });

  it("has no Edit for somebody who may only look, and nothing at all without access", () => {
    state.assignments = assignments(false);
    show();
    expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
    cleanup();
    state = { assignments: null, error: "Forbidden", saveError: null };
    show();
    expect(screen.queryByText("Position & reporting")).toBeNull();
  });
});
