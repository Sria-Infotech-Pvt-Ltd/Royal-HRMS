// @vitest-environment jsdom
// Employee directory: the date of joining is corrected inline (PATCH of the employee record). Someone who may edit employees
// can correct it before onboarding completes; afterwards nobody is offered the pencil, as the server requires.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";

const permissions = vi.hoisted(() => ({ granted: new Set<string>() }));
const api = vi.hoisted(() => ({ patch: vi.fn() }));

vi.mock("@/hooks/usePermission", () => ({ usePermission: (code: string) => permissions.granted.has(code) }));
vi.mock("@/lib/clientApi", () => ({ default: { patch: api.patch } }));

import EditJoiningDateControl from "./EditJoiningDateControl";

beforeEach(() => { permissions.granted = new Set(["employees.edit"]); api.patch.mockReset(); });
afterEach(() => cleanup());

const pencil = () => screen.queryByRole("button", { name: /Date of joining/ });

describe("EditJoiningDateControl", () => {
  it("lets someone who edits employees correct a joining date that is not locked", async () => {
    api.patch.mockResolvedValue({ data: { message: "Employee updated successfully." } });
    const onSaved = vi.fn();
    render(<EditJoiningDateControl employeeCode="EMP00128" dateOfJoining="2025-01-06" isLocked={false} onSaved={onSaved} />);
    fireEvent.click(pencil() as HTMLElement);
    fireEvent.change(screen.getByPlaceholderText("DD-MM-YYYY"), { target: { value: "01-01-2025" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(api.patch).toHaveBeenCalledWith(API.employees.detail("EMP00128"), { date_of_joining: "2025-01-01" });
    expect(screen.getByText("01-01-2025")).toBeTruthy();
  });

  it("offers a locked (onboarded) joining date to nobody, System Admins included", () => {
    const { unmount } = render(<EditJoiningDateControl employeeCode="EMP00128" dateOfJoining="2025-01-06" isLocked />);
    expect(pencil()).toBeNull();
    unmount();
    permissions.granted = new Set(["employees.edit", "settings.edit"]);
    render(<EditJoiningDateControl employeeCode="EMP00128" dateOfJoining="2025-01-06" isLocked />);
    expect(pencil()).toBeNull();
    expect(screen.getByText("06-01-2025")).toBeTruthy();
  });

  it("shows the server's refusal and keeps the old date", async () => {
    api.patch.mockRejectedValue({ message: "This joining date overlaps an earlier employment." });
    render(<EditJoiningDateControl employeeCode="EMP00128" dateOfJoining="2025-01-06" isLocked={false} />);
    fireEvent.click(pencil() as HTMLElement);
    fireEvent.change(screen.getByPlaceholderText("DD-MM-YYYY"), { target: { value: "01-01-2020" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "This joining date overlaps an earlier employment.");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("06-01-2025")).toBeTruthy();
  });
});
