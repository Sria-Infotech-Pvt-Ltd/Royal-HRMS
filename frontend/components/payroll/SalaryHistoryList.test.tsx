// @vitest-environment jsdom
// Salary history: only a past salary the server allows offers Delete, it asks once, and a refusal is shown in place.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EmployeeSalaryConfig } from "@/types/payroll";
import SalaryHistoryList from "./SalaryHistoryList";

const server = vi.hoisted(() => ({ delete: vi.fn(), get: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: server }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));

const record = (id: string, canDelete: boolean) => ({
  id, annual_ctc: "240000.00", monthly_ctc: "20000.00", effective_from: "2025-06-01", effective_to: "2025-10-31", state: "past",
  is_historical_correction: canDelete, can_delete: canDelete, created_at: "2026-12-24T05:00:00Z", updated_at: "2026-12-24T05:00:00Z",
}) as unknown as EmployeeSalaryConfig;

beforeEach(() => { server.delete.mockReset(); });
afterEach(() => cleanup());

describe("SalaryHistoryList", () => {
  it("deletes a past salary after asking, and passes on the server's message", async () => {
    server.delete.mockResolvedValue({ data: { message: "Past salary deleted." } });
    const onDeleted = vi.fn();
    render(<SalaryHistoryList rows={[record("current", false), record("mistake", true)]} onDeleted={onDeleted} />);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));   // one button: the other record has none
    expect(server.delete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await vi.waitFor(() => expect(onDeleted).toHaveBeenCalledWith("Past salary deleted."));
    expect(server.delete).toHaveBeenCalledExactlyOnceWith("/payroll/employee-salary/mistake/");
  });

  it("says so when no salary would be left for its dates", () => {
    render(<SalaryHistoryList rows={[{ ...record("first", true), delete_leaves_no_salary: true }]} onDeleted={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByText(/will then have no salary for its dates/)).toBeTruthy();
  });

  it("shows why a salary has to stay", async () => {
    server.delete.mockRejectedValue({ message: "Payroll for Jun 2025 was released on this salary." });
    const onDeleted = vi.fn();
    render(<SalaryHistoryList rows={[record("mistake", true)]} onDeleted={onDeleted} />);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Payroll for Jun 2025 was released on this salary.")).toBeTruthy();
    expect(onDeleted).not.toHaveBeenCalled();
  });

  it("offers nothing to delete where deleting is not handled", () => {
    render(<SalaryHistoryList rows={[record("mistake", true)]} />);
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });
});
