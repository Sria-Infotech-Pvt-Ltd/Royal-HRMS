// @vitest-environment jsdom
// The confirmation card on the employee's record: a scheduled confirmation can be applied now, after one question.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const post = vi.fn();
const showToast = vi.fn();
const confirm = vi.fn();
let canApply = true;
const SCHEDULED = { status: "scheduled", effective_date: "2099-01-01", apply_error: "" };
let record: Record<string, unknown> = SCHEDULED;

vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args), get: vi.fn() } }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/components/DialogProvider", () => ({ useConfirm: () => confirm }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({ data: { can_apply: canApply, confirmation: record }, refetchQuietly: vi.fn() }),
}));

import ConfirmationSection from "./ConfirmationSection";

beforeEach(() => { post.mockReset(); showToast.mockReset(); confirm.mockReset(); canApply = true; record = SCHEDULED; });
afterEach(cleanup);

it("confirms now after asking, and tells the page that the employee changed", async () => {
  const onConfirmed = vi.fn();
  confirm.mockResolvedValue(true);
  post.mockResolvedValue({ data: { message: "Employee confirmed. Employee ID: 7700001." } });
  render(<ConfirmationSection employeeCode="EMP0001" onConfirmed={onConfirmed} />);
  fireEvent.click(screen.getByRole("button", { name: "Confirm now" }));
  await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
  expect(post.mock.calls).toEqual([["/employees/EMP0001/confirmation/apply-now/"]]);
  expect(showToast).toHaveBeenCalledWith("Employee confirmed. Employee ID: 7700001.", "success");
});

it("does nothing when the question is answered with no, and shows why when the server refuses", async () => {
  const onConfirmed = vi.fn();
  confirm.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  post.mockRejectedValue({ response: { data: { message: "No statutory rules are set up." } } });
  render(<ConfirmationSection employeeCode="EMP0001" onConfirmed={onConfirmed} />);
  fireEvent.click(screen.getByRole("button", { name: "Confirm now" }));
  await waitFor(() => expect(confirm).toHaveBeenCalledTimes(1));
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Confirm now" }));
  await waitFor(() => expect(showToast).toHaveBeenCalledWith("No statutory rules are set up.", "error"));
  expect(onConfirmed).not.toHaveBeenCalled();
});

it("shows no buttons to somebody who may not confirm", () => {
  canApply = false;
  render(<ConfirmationSection employeeCode="EMP0001" onConfirmed={vi.fn()} />);
  expect(screen.queryByRole("button")).toBeNull();
});

it("keeps no documents and no earlier ID on the record once the employee is confirmed", async () => {
  record = { status: "applied", effective_date: "2027-01-01", new_employee_id: "7700001", email_state: "sent", email_error: "", email_attempts: 1 };
  post.mockResolvedValue({ data: { message: "The letters were e-mailed." } });
  render(<ConfirmationSection employeeCode="7700001" onConfirmed={vi.fn()} />);
  expect(screen.getByText("Confirmed from")).toBeTruthy();
  expect(screen.queryByText(/Earlier employee ID|Offer letter|Internship certificate/)).toBeNull();
  expect(screen.getAllByRole("button")).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: /Resend/ }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/employees/7700001/confirmation/resend/"));
});
