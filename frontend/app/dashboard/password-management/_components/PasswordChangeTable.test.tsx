// @vitest-environment jsdom
// Admin Changed Employee Passwords table: the seven columns; the new password masked until shown, copied with a message, gone
// once it is cleared; "Not retrievable" for any other change; Change Password only where it applies; what an empty list says.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { EmployeePasswordRow } from "@/types/passwordManagement";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_, name: string) => params?.[name] ?? "") }));
const showToast = vi.fn();
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/lib/auth", () => ({ getStoredUser: () => ({ userId: "admin-1" }) }));

import { clearOneTimePasswords, rememberOneTimePassword } from "@/lib/oneTimePasswords";
import PasswordChangeTable from "./PasswordChangeTable";

const PASSWORD = "Assigned#Pass2026";
const ROW: EmployeePasswordRow = {
  employee: "emp-1", employee_code: "E-1", employee_name: "Asha Rao", branch: "Branch One", department: "Finance", employee_type: "Permanent",
  is_active: true, change_id: "change-1", changed_at: "2026-12-16T09:30:00", changed_by_name: "Admin One", is_assigned_password_current: true,
  can_change_password: true,
};
const onChangePassword = vi.fn();
const onShowHistory = vi.fn();
const table = (row: Partial<EmployeePasswordRow> = {}) => (
  <PasswordChangeTable rows={[{ ...ROW, ...row }]} loading={false} error={null} isFiltered={false} onRetry={vi.fn()} onChangePassword={onChangePassword} onShowHistory={onShowHistory} />
);

beforeEach(() => { showToast.mockReset(); });
afterEach(() => { cleanup(); clearOneTimePasswords(); });

describe("Admin Changed Employee Passwords table", () => {
  it("has only the seven columns, with the ID under the name and the administrator under the time", () => {
    render(table());
    expect(screen.getAllByRole("columnheader").map(cell => cell.textContent)).toEqual([
      "Employee", "Branch", "Department", "Employee Type", "New Password", "Last Updated", "Actions",
    ]);
    const cells = screen.getAllByRole("cell");
    expect(cells[0].textContent).toBe("Asha RaoE-1");
    expect(cells[3].textContent).toBe("Permanent");
    expect(cells[4].textContent).toBe("Not retrievable");
    expect(cells[5].textContent).toBe("16-12-2026, 09:30Admin One");
  });

  it("says Not assigned when the employee has no employment type", () => {
    render(table({ employee_type: "" }));
    expect(screen.getAllByRole("cell")[3].textContent).toBe("Not assigned");
  });

  it("tells an empty list apart from filters that match nobody", () => {
    const empty = (isFiltered: boolean) => (
      <PasswordChangeTable rows={[]} loading={false} error={null} isFiltered={isFiltered} onRetry={vi.fn()} onChangePassword={onChangePassword} onShowHistory={onShowHistory} />
    );
    const view = render(empty(false));
    expect(screen.getByRole("status").textContent).toBe("No administrator has changed an employee's password yet.");
    view.rerender(empty(true));
    expect(screen.getByRole("status").textContent).toBe("No employees match your filters.");
  });

  it("masks the new password, shows and hides it, and copies it with a message", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(table());
    act(() => rememberOneTimePassword("emp-1", { password: PASSWORD, changeId: "change-1", assignedBy: "admin-1" }));
    expect(screen.queryByText(PASSWORD)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(screen.getByText(PASSWORD)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(screen.queryByText(PASSWORD)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Copy Password" }));
    await waitFor(() => expect(showToast).toHaveBeenCalledWith("Password copied.", "success"));
    expect(writeText).toHaveBeenCalledWith(PASSWORD);
    act(() => clearOneTimePasswords());
    expect(screen.getByText("Not retrievable")).toBeTruthy();
  });

  it("starts masked again for the next password, and never shows one that a later change replaced", () => {
    const view = render(table());
    act(() => rememberOneTimePassword("emp-1", { password: PASSWORD, changeId: "change-1", assignedBy: "admin-1" }));
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    view.rerender(table({ change_id: "change-2" }));   // someone else changed it since
    expect(screen.getByText("Not retrievable")).toBeTruthy();
    act(() => rememberOneTimePassword("emp-1", { password: "Second#Pass2026", changeId: "change-2", assignedBy: "admin-1" }));
    expect(screen.queryByText("Second#Pass2026")).toBeNull();
    expect(screen.getByRole("button", { name: "Show password" })).toBeTruthy();
    view.rerender(table({ change_id: "change-2", is_assigned_password_current: false }));   // the employee chose their own since
    expect(screen.getByText("Not retrievable")).toBeTruthy();
  });

  it("offers Change Password only where it applies, and View History on every row", () => {
    const view = render(table());
    fireEvent.click(screen.getByRole("button", { name: "Change password of Asha Rao" }));
    fireEvent.click(screen.getByRole("button", { name: "Password change history of Asha Rao" }));
    expect(onChangePassword).toHaveBeenCalledWith(ROW);
    expect(onShowHistory).toHaveBeenCalledWith(ROW);
    view.rerender(table({ is_active: false, is_assigned_password_current: false, can_change_password: false }));   // has left
    expect(screen.getByRole("button", { name: "Change password of Asha Rao" })).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Password change history of Asha Rao" })).toHaveProperty("disabled", false);
  });
});
