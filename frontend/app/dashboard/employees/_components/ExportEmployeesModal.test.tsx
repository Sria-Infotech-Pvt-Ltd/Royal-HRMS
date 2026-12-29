// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { EmployeeExportCatalogue, EmployeeExportField, EmployeeExportRequest } from "@/types/employeeExport";

const post = vi.fn();
const downloadBlob = vi.fn();
const fetchedUrls: (string | null)[] = [];
let state: { data: EmployeeExportCatalogue | null; loading: boolean; error: string | null };
vi.mock("@/hooks/useFetch", () => ({ useFetch: (url: string | null) => { fetchedUrls.push(url); return { ...state, refetch: vi.fn() }; } }));
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));
vi.mock("@/lib/downloadBlob", () => ({ downloadBlob: (...args: unknown[]) => downloadBlob(...args), filenameFromDisposition: () => "employees.xlsx" }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));

import ExportEmployeesModal from "./ExportEmployeesModal";

const field = (key: string, label: string, extra: Partial<EmployeeExportField> = {}): EmployeeExportField =>
  ({ key, label, is_default: false, is_sensitive: false, is_locked: false, ...extra });
const CATALOGUE: EmployeeExportCatalogue = {
  employee_count: 12,
  categories: [
    { key: "personal", label: "Personal Information", fields: [field("full_name", "Full Name", { is_default: true }), field("gender", "Gender")] },
    { key: "bank", label: "Bank Details", fields: [field("account_number", "Bank Account Number", { is_sensitive: true, is_locked: true }), field("bank_name", "Bank Name")] },
  ],
};
const onClose = vi.fn();
const REQUEST: EmployeeExportRequest = {
  toolbar: { branch: "Pune", status: "active" }, filters: [{ field: "work_email", op: "is_empty", value: null }], sort: { field: "gender", direction: "asc" },
};
const show = (employeeCount = 12, columns: string[] = []) => render(<ExportEmployeesModal columns={columns} employeeCount={employeeCount} request={REQUEST} onClose={onClose} />);
const box = (name: string) => screen.getByRole("checkbox", { name }) as HTMLInputElement;
const exportButton = () => screen.getByRole("button", { name: "Export Excel" }) as HTMLButtonElement;

beforeEach(() => { state = { data: CATALOGUE, loading: false, error: null }; fetchedUrls.length = 0; post.mockReset(); downloadBlob.mockReset(); onClose.mockReset(); });
afterEach(() => cleanup());

describe("ExportEmployeesModal", () => {
  it("opens with the table's columns and downloads them, with everyone the table lists", async () => {
    post.mockResolvedValue({ data: new Blob(["x"]), headers: {} });
    show(12, ["bank_name", "account_number", "gender"]);
    expect(fetchedUrls[0]).toBe(API.employees.exportFields);       // no filter (it can hold a name) in the address
    expect(screen.getByText("3 of 3 fields selected")).toBeTruthy();
    expect(screen.getByText("All 12 employees in the table will be exported, with the columns ticked here.")).toBeTruthy();
    fireEvent.click(exportButton());
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith(API.employees.export, { fields: ["full_name", "bank_name", "gender"], ...REQUEST }, expect.objectContaining({ responseType: "blob" }));
    expect(downloadBlob).toHaveBeenCalledTimes(1);
  });

  it("Select All leaves locked fields out; Clear All blocks the export and says why", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Select All" }));
    expect(screen.getByText("3 of 3 fields selected")).toBeTruthy();
    expect(box("Bank Account Number Permission required").checked).toBe(false);
    expect(box("Bank Account Number Permission required").disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Clear All" }));
    expect(screen.getByRole("alert").textContent).toBe("Choose at least one field.");
    expect(exportButton().disabled).toBe(true);
  });

  it("searches fields and keeps the selection of hidden ones; a category heading switches its fields", () => {
    show();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "bank name" } });
    expect(screen.queryByRole("checkbox", { name: "Full Name" })).toBeNull();
    fireEvent.click(box("Bank Details"));
    expect(screen.getByText("2 of 3 fields selected")).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    expect(screen.getByText("No fields match your search.")).toBeTruthy();
  });

  it("keeps the dialog and the choice when the server refuses, showing its reason", async () => {
    post.mockRejectedValue({ response: { status: 400, data: { message: "Narrow the directory filters and try again." } } });
    show();
    fireEvent.click(exportButton());
    expect((await screen.findByRole("alert")).textContent).toContain("Narrow the directory filters");
    expect(onClose).not.toHaveBeenCalled();
    expect(box("Full Name").checked).toBe(true);
  });

  it("shows loading, a load error with a retry, and nobody to export", () => {
    state = { data: null, loading: true, error: null };
    show();
    expect(screen.getByRole("status").textContent).toContain("Loading");
    cleanup();
    state = { data: null, loading: false, error: "Failed to load" };
    show();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    cleanup();
    state = { data: CATALOGUE, loading: false, error: null };
    show(0);
    expect(exportButton().disabled).toBe(true);
  });
});
