// @vitest-environment jsdom
// An administrator gives and takes back the right to change positions directly.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";
import type { PositionEditorSettings } from "@/types/positionChange";

const server = vi.hoisted(() => ({ settings: null as unknown, post: vi.fn(), remove: vi.fn(), confirm: vi.fn(), showToast: vi.fn(), refetchQuietly: vi.fn() }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: server.settings, loading: false, error: null, refetch: vi.fn(), refetchQuietly: server.refetchQuietly }) }));
vi.mock("@/lib/clientApi", () => ({ default: { post: server.post, delete: server.remove } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: server.showToast }) }));
vi.mock("@/components/DialogProvider", () => ({ useConfirm: () => server.confirm }));

import PositionChangeEditors from "./PositionChangeEditors";

const settings = (over: Partial<PositionEditorSettings> = {}): PositionEditorSettings => ({
  is_ready: true, waiting_message: "",
  editors: [{ id: "row-1", name: "Hari Editor", employee_id: "10000005", branch_name: null, granted_by_name: "Asha Admin", is_effective: true, created_at: "2026-12-30T10:00:00Z" }],
  eligible: [{ id: "u-1", employee_id: "10000006", name: "Meera Helper", branch: "North", role: "HR Executive" }], ...over,
});
const show = (over: Partial<PositionEditorSettings> = {}) => { server.settings = settings(over); render(<PositionChangeEditors branches={[{ id: "1", name: "North" }]} />); };

beforeEach(() => { for (const spy of [server.post, server.remove, server.confirm, server.showToast, server.refetchQuietly]) spy.mockReset(); server.post.mockResolvedValue({}); server.remove.mockResolvedValue({}); server.confirm.mockResolvedValue(true); });
afterEach(cleanup);

describe("Who may change position and org unit", () => {
  it("lists the people who have the access, and gives it to one more for a company code", async () => {
    show();
    expect(screen.getByText("Hari Editor (10000005)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Select an employee…" }));
    fireEvent.click(screen.getByText(/^Meera Helper/));
    fireEvent.change(screen.getByLabelText("Company code"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: /Give access/ }));
    await waitFor(() => expect(server.post).toHaveBeenCalledWith(API.positionChanges.editors, { user: "u-1", branch: "1" }));
    await waitFor(() => expect(server.showToast).toHaveBeenCalledWith("Access given.", "success"));
    expect(server.refetchQuietly).toHaveBeenCalled();
  });

  it("takes the access back only after a confirmation", async () => {
    show();
    server.confirm.mockResolvedValueOnce(false);
    fireEvent.click(screen.getByRole("button", { name: "Remove Hari Editor" }));
    await waitFor(() => expect(server.confirm).toHaveBeenCalledTimes(1));
    expect(server.remove).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Remove Hari Editor" }));
    await waitFor(() => expect(server.remove).toHaveBeenCalledWith(API.positionChanges.editor("row-1")));
  });

  it("shows the server's reason when it refuses", async () => {
    server.post.mockRejectedValue({ response: { status: 403, data: { success: false, message: "You cannot give yourself this right. Ask another administrator.", data: null } } });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Select an employee…" }));
    fireEvent.click(screen.getByText(/^Meera Helper/));
    fireEvent.click(screen.getByRole("button", { name: /Give access/ }));
    expect(await screen.findByText(/You cannot give yourself this right/)).toBeTruthy();
  });

  it("says it waits for a database update and takes no input until then", () => {
    show({ is_ready: false, waiting_message: "This feature is waiting for a database update.", editors: [] });
    expect(screen.getByRole("status").textContent).toContain("waiting for a database update");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: /Give access/ }).disabled).toBe(true);
  });
});
