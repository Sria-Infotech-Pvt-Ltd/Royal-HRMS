// @vitest-environment jsdom
// "My documents": every document HR has not verified yet can be edited and saved.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";

const api = vi.hoisted(() => ({ patch: vi.fn(), post: vi.fn(), delete: vi.fn() }));
const showToast = vi.hoisted(() => vi.fn());
const refetch = vi.hoisted(() => vi.fn());

const base = { category: "other", category_display: "Other", file_url: null, expiry_date: null, tax_item: "", reference_number: "", submitted_at: "", reviewed_at: null, created_at: "", updated_at: "" };
const ROWS = [
  { ...base, id: "onb-7", source: "onboarding", title: "Cancelled Cheque", file_name: "cheque.pdf", status: "pending", status_display: "Pending" },
  { ...base, id: "s-1", source: "submission", title: "visa.pdf", file_name: "visa.pdf", status: "rejected", status_display: "Rejected", expiry_date: "2028-01-31" },
  { ...base, id: "s-2", source: "submission", title: "degree.pdf", file_name: "degree.pdf", status: "verified", status_display: "Verified" },
];

vi.mock("@/lib/clientApi", () => ({ default: api }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: { results: ROWS, count: ROWS.length }, loading: false, error: null, refetch }) }));
vi.mock("./MyLettersCard", () => ({ default: () => null }));

import MyDocumentsTab from "./MyDocumentsTab";

const sentTo = (call: unknown[]) => ({ url: call[0], values: Object.fromEntries((call[1] as FormData).entries()) });
const pickFile = (dialog: HTMLElement, file: File) => fireEvent.change(dialog.querySelector("input[type=file]") as HTMLInputElement, { target: { files: [file] } });

beforeEach(() => {
  api.patch.mockReset(); showToast.mockReset(); refetch.mockReset();
  URL.createObjectURL = vi.fn(() => "blob:test");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => cleanup());

describe("My documents", () => {
  it("offers Edit for every document that is not verified, and Delete only for the employee's own", () => {
    render(<MyDocumentsTab />);
    expect(screen.getByRole("button", { name: "Edit Cancelled Cheque" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Edit visa.pdf" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit degree.pdf" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete cheque.pdf" })).toBeNull();
    expect(screen.getByRole("button", { name: "Delete visa.pdf" })).toBeTruthy();
  });

  it("replaces the file of a document that came with onboarding", async () => {
    api.patch.mockResolvedValue({ data: {} });
    render(<MyDocumentsTab />);
    fireEvent.click(screen.getByRole("button", { name: "Edit Cancelled Cheque" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByLabelText("Document category")).toBeNull();
    expect(within(dialog).getByRole("button", { name: "Save" }).hasAttribute("disabled")).toBe(true);
    pickFile(dialog, new File(["%PDF-1.4"], "better.pdf", { type: "application/pdf" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(showToast).toHaveBeenCalledWith("Document saved. HR will verify it again.", "success"));
    const sent = sentTo(api.patch.mock.calls[0]);
    expect(sent.url).toBe(API.myDocuments.onboardingDocument("7"));
    expect(Object.keys(sent.values)).toEqual(["file"]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(refetch).toHaveBeenCalled();
  });

  it("sends only the changed category, and keeps the dialog open with the reason when it is refused", async () => {
    api.patch.mockRejectedValue({ response: { status: 400, data: { message: "A verified document cannot be changed. Please contact HR." } } });
    render(<MyDocumentsTab />);
    fireEvent.click(screen.getByRole("button", { name: "Edit visa.pdf" }));
    fireEvent.change(screen.getByLabelText("Document category", { selector: "#edit-document-category" }), { target: { value: "identity" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByText("A verified document cannot be changed. Please contact HR.")).toBeTruthy());
    expect(sentTo(api.patch.mock.calls[0])).toEqual({ url: API.myDocuments.submissionDetail("s-1"), values: { category: "identity" } });
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("does not take a half-typed expiry date for none", async () => {
    api.patch.mockResolvedValue({ data: {} });
    render(<MyDocumentsTab />);
    fireEvent.click(screen.getByRole("button", { name: "Edit visa.pdf" }));
    const dialog = screen.getByRole("dialog");
    const box = within(dialog).getByLabelText("Expiry date (if applicable)");
    const save = within(dialog).getByRole("button", { name: "Save" });
    fireEvent.change(box, { target: { value: "15-0" } });
    expect(save.hasAttribute("disabled")).toBe(true);
    fireEvent.change(box, { target: { value: "" } });
    expect(save.hasAttribute("disabled")).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(sentTo(api.patch.mock.calls[0]).values).toEqual({ expiry_date: "" }));
  });

  it("refuses a file of another kind before anything is sent", () => {
    render(<MyDocumentsTab />);
    fireEvent.click(screen.getByRole("button", { name: "Edit visa.pdf" }));
    const dialog = screen.getByRole("dialog");
    pickFile(dialog, new File(["x"], "virus.exe", { type: "application/x-msdownload" }));
    expect(within(dialog).getByRole("alert")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Save" }).hasAttribute("disabled")).toBe(true);
  });
});
