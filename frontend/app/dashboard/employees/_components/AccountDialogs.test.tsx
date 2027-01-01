// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("@/hooks/useI18n", () => ({
  useT: () => (text: string, params?: Record<string, string | number>) =>
    text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")),
}));
const showToast = vi.fn();
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import AccountAccessModal from "./AccountAccessModal";

const target = { uuid: "emp-uuid", name: "Asha Rao", code: "E-1", department: "Finance", designation: "Analyst", isDisabled: false };

beforeEach(() => {
  post.mockReset();
  showToast.mockReset();
});
afterEach(() => cleanup());

describe("Disable Employee Account", () => {
  it("shows the employee, needs a reason, then disables and reports the server's message", async () => {
    const onChanged = vi.fn();
    const onClose = vi.fn();
    post.mockResolvedValue({ data: { message: "Account disabled.", data: {} } });
    render(<AccountAccessModal target={target} change="disable" onClose={onClose} onChanged={onChanged} />);
    expect(screen.getByText(/Are you sure you want to disable this employee account\?/)).toBeTruthy();
    expect(screen.getByText(/left out of payroll, attendance, leave, notices, approvals and Project Budgeting/)).toBeTruthy();
    expect(screen.getByText(/already calculated, recalculate it/)).toBeTruthy();
    expect(screen.getByText("Finance")).toBeTruthy();
    expect(screen.getByText("Enabled")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Disable Employee" }));
    expect(screen.getByRole("alert").textContent).toBe("Enter the reason for disabling this account.");
    expect(post).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/Reason for disabling/), { target: { value: "Security review" } });
    fireEvent.click(screen.getByRole("button", { name: "Disable Employee" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith("/employees/emp-uuid/account/disable/", { reason: "Security review" });
    expect(showToast).toHaveBeenCalledWith("Account disabled.", "success");
    expect(onClose).toHaveBeenCalled();
  });

  it("keeps the dialog open with the server's refusal", async () => {
    post.mockRejectedValue({ response: { status: 403, data: { message: "You cannot manage the account of someone who holds access you do not have." } } });
    render(<AccountAccessModal target={target} change="disable" onClose={vi.fn()} onChanged={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Reason for disabling/), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Disable Employee" }));
    expect(await screen.findByText(/holds access you do not have/)).toBeTruthy();
  });
});
