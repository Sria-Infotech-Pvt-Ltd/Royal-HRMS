// @vitest-environment jsdom
// Change Password (Employees > Actions, Organization > Admin Changed Employee Passwords): name, ID and registered e-mail read-only;
// new password twice with Show / Hide; the confirmation checked before sending; one request for a double click; the server's
// own message shown, success or refusal; after a success the password is shown once with Copy Password, then gone.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { AdminChangePasswordDetails } from "@/types/accountAccess";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));
let details: AdminChangePasswordDetails | null = null;
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: details, loading: false, error: null, refetch: vi.fn() }) }));

import ChangePasswordModal from "./ChangePasswordModal";

const SUCCESS = "Employee password changed successfully. The employee can now log in using the new password.";

beforeEach(() => {
  post.mockReset();
  details = { employee: { id: "emp-uuid", full_name: "Asha Rao", employee_id: "E-1", email: "asha@example.com", account_access: "enabled" } };
});
afterEach(() => cleanup());

function typePasswords(password: string, confirm: string) {
  fireEvent.change(screen.getByLabelText(/^New password/), { target: { value: password } });
  fireEvent.change(screen.getByLabelText(/Confirm new password/), { target: { value: confirm } });
}

describe("Change Password", () => {
  it("shows the employee read-only, with Show / Hide on both password fields and no old password", () => {
    render(<ChangePasswordModal employeeUuid="emp-uuid" onClose={vi.fn()} />);
    expect(screen.getByText("asha@example.com")).toBeTruthy();
    expect(screen.getByText("E-1")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /email/i })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Show password" })).toHaveLength(2);
    expect(screen.queryByLabelText(/Your password|Current password|Old password/)).toBeNull();
  });

  it("checks the confirmation, then sends once and shows the server's success message", async () => {
    let resolve: (value: unknown) => void = () => undefined;
    post.mockReturnValue(new Promise(done => { resolve = done; }));
    render(<ChangePasswordModal employeeUuid="emp-uuid" onClose={vi.fn()} />);
    typePasswords("Assigned#Pass2026", "Other#Pass2026");
    fireEvent.click(screen.getByRole("button", { name: "Change Password" }));
    expect(screen.getByRole("alert").textContent).toBe("The two passwords do not match.");
    expect(post).not.toHaveBeenCalled();
    typePasswords("Assigned#Pass2026", "Assigned#Pass2026");
    fireEvent.click(screen.getByRole("button", { name: "Change Password" }));
    fireEvent.click(screen.getByRole("button", { name: "Changing…" }));   // a second click while it is on its way
    resolve({ data: { message: SUCCESS, data: { email_sent: true, account_access: "enabled" } } });
    expect(await screen.findByText(SUCCESS)).toBeTruthy();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith("/employees/emp-uuid/change-password/", {
      password: "Assigned#Pass2026", confirm_password: "Assigned#Pass2026",
    });
  });

  it("keeps the dialog open with the server's own validation message", async () => {
    post.mockRejectedValue({ message: "This password is too common.", status: 400 });
    const onChanged = vi.fn();
    render(<ChangePasswordModal employeeUuid="emp-uuid" onClose={vi.fn()} onChanged={onChanged} />);
    typePasswords("password", "password");
    fireEvent.click(screen.getByRole("button", { name: "Change Password" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("This password is too common."));
    expect(screen.getByLabelText(/^New password/)).toBeTruthy();
    expect(onChanged).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Copy Password/ })).toBeNull();
  });

  it("shows the new password once with Copy Password, tells the caller, and forgets it when closed", async () => {
    post.mockResolvedValue({ data: { message: SUCCESS, data: { email_sent: true, account_access: "enabled" } } });
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const onChanged = vi.fn();
    const view = render(<ChangePasswordModal employeeUuid="emp-uuid" onClose={vi.fn()} onChanged={onChanged} />);
    typePasswords("Assigned#Pass2026", "Assigned#Pass2026");
    fireEvent.click(screen.getByRole("button", { name: "Change Password" }));
    const shown = await screen.findByDisplayValue("Assigned#Pass2026");
    expect(shown.getAttribute("readonly")).not.toBeNull();
    expect(onChanged).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: /Copy Password/ }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Assigned#Pass2026"));
    expect(await screen.findByRole("button", { name: /Copied/ })).toBeTruthy();
    view.unmount();
    render(<ChangePasswordModal employeeUuid="emp-uuid" onClose={vi.fn()} />);   // opened again: a fresh form, nothing to reveal
    expect(screen.queryByDisplayValue("Assigned#Pass2026")).toBeNull();
    expect(screen.getByRole("button", { name: "Change Password" })).toBeTruthy();
  });

  it("is only the name, the ID and the two fields on Admin Changed Employee Passwords, and leaves the result to that page", async () => {
    post.mockResolvedValue({ data: { message: SUCCESS, data: { email_sent: false, account_access: "enabled", change_id: "change-1" } } });
    const onChanged = vi.fn();
    render(<ChangePasswordModal employeeUuid="emp-uuid" isSimple onClose={vi.fn()} onChanged={onChanged} />);
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText("E-1")).toBeTruthy();
    expect(screen.queryByText("asha@example.com")).toBeNull();
    typePasswords("Assigned#Pass2026", "Assigned#Pass2026");
    fireEvent.click(screen.getByRole("button", { name: "Change Password" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledWith({ message: SUCCESS, emailSent: false }));
    expect(screen.queryByRole("button", { name: /Copy Password/ })).toBeNull();
  });
});
