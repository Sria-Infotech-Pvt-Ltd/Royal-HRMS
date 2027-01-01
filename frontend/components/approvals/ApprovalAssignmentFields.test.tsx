// @vitest-environment jsdom
// Who somebody reports to and who approves: the organisation chart's answers are shown, only two people can be picked.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EMPTY_APPROVER_SELECTION, type ApproverSelection, type AutomaticApprovers } from "@/types/approvers";

const PEOPLE = [
  { id: "u-1", employee_id: "9000002", full_name: "Asha Menon", role: "Team Lead", branch: "Hyderabad", department: "Delivery" },
  { id: "u-2", employee_id: "9000003", full_name: "Ravi Teja", role: "Architect", branch: "Hyderabad", department: "Platform" },
];
const list = { options: PEOPLE, loading: false, error: null, refetch: vi.fn(), refetchQuietly: vi.fn() };
vi.mock("@/hooks/useApproverChoices", () => ({
  useApproverChoices: () => ({
    dottedLine: PEOPLE, hrPartners: PEOPLE, loading: false, failed: false, lists: { dottedLine: list, hrPartners: list },
    rule: { l1: "", l2: "", l1_kind: "reporting_manager", l2_kind: "next_manager" },
  }),
}));

import ApprovalAssignmentFields from "./ApprovalAssignmentFields";

afterEach(() => cleanup());

const automatic: AutomaticApprovers = {
  reporting_manager: { user: { full_name: "Vikram Rao", role: "Head of Delivery" }, message: "" },
  l1: { user: { full_name: "Vikram Rao", role: "Head of Delivery" }, message: "" },
  l2: { user: null, message: "Nobody is placed further up in the organisation chart, so the first approval is the final one." },
};
function show(value: ApproverSelection = EMPTY_APPROVER_SELECTION, employeeId?: string) {
  const onChange = vi.fn();
  render(<ApprovalAssignmentFields value={value} onChange={onChange} automatic={automatic} employeeId={employeeId} />);
  return onChange;
}
const box = (label: string) => screen.getByLabelText<HTMLInputElement>(label);

it("shows the reporting manager, L1 and L2 read-only, from the organisation chart", () => {
  show();
  for (const [label, value] of [["Reporting manager", "Vikram Rao — Head of Delivery"], ["L1 approver", "Vikram Rao — Head of Delivery"], ["L2 approver", "Not assigned"]]) {
    expect(box(label).value).toBe(value);
    expect(box(label).readOnly).toBe(true);
  }
});

it("says why nobody approves at L2", () => {
  show();
  const warning = screen.getByRole("status");
  expect(warning.textContent).toContain("the first approval is the final one");
  expect(warning.className).toContain("is-warning");
});

it("finds a dotted-line manager by typing and passes on the choice", () => {
  const onChange = show();
  fireEvent.click(screen.getByRole("button", { name: "None: the reporting manager does it" }));
  fireEvent.change(screen.getByPlaceholderText("Search by name, role, branch or department…"), { target: { value: "platform" } });
  expect(screen.queryByText(/^Asha Menon/)).toBeNull();
  fireEvent.click(screen.getByText(/^Ravi Teja/));
  expect(onChange).toHaveBeenCalledWith({ dotted_line_manager_id: "u-2", hr_id: "" });
});

it("says on an employee's record that L1 follows a new dotted-line manager only after saving", () => {
  show({ dotted_line_manager_id: "u-2", hr_id: "" }, "9000001");
  expect(screen.getByText("Follows the new dotted-line manager after saving.")).toBeTruthy();
});
