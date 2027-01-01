// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import { NO_TOOLBAR_FILTERS } from "@/lib/employeeDirectoryToolbar";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { post } }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_match, key: string) => String(vars?.[key] ?? "")) }));

import AiAssistPanel from "./AiAssistPanel";

const DEPARTMENTS = ["Mobile"];
const BRANCHES = ["Kondapur"];
const FIELDS = new Map();

function mount() {
  const onApply = vi.fn();
  const onClose = vi.fn();
  render(<AiAssistPanel departments={DEPARTMENTS} branches={BRANCHES} fields={FIELDS} onApply={onApply} onClose={onClose} />);
  return { onApply, onClose };
}
const box = () => screen.getByRole("textbox", { name: "Who are you looking for?" });
const type = (value: string) => fireEvent.change(box(), { target: { value } });
const applyButton = () => screen.getByRole<HTMLButtonElement>("button", { name: "Apply filters" });

beforeEach(() => { post.mockResolvedValue({ data: { data: { count: 4 } } }); });
afterEach(() => { cleanup(); post.mockReset(); });

describe("AI Assist", () => {
  it("says what it understood and how many employees match, then applies exactly that", async () => {
    const { onApply, onClose } = mount();
    expect(applyButton().disabled).toBe(true);
    type("show all active interns in Mobile");
    expect(await screen.findByText("Matching employees: 4")).toBeTruthy();
    expect(screen.getAllByRole("listitem").map(item => item.textContent)).toEqual(["Status: Active", "Department: Mobile", "Employee Type: Intern"]);
    expect(post).toHaveBeenCalledWith(API.employees.directory.list, expect.objectContaining({ page_size: 1, toolbar: { status: "active", department: "Mobile", employee_type: "Intern" } }));
    fireEvent.click(applyButton());
    await waitFor(() => expect(onApply).toHaveBeenCalledWith({ toolbar: { ...NO_TOOLBAR_FILTERS, status: "active", dept: "Mobile", employmentType: "Intern" }, search: "", filters: [] }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledTimes(1);       // the count that was shown is not asked for again
  });

  it("applies on Enter without waiting for the count, and keeps Shift+Enter for a new line", async () => {
    const { onApply } = mount();
    type("employees at Kondapur");
    fireEvent.keyDown(box(), { key: "Enter", shiftKey: true });
    expect(post).not.toHaveBeenCalled();
    fireEvent.keyDown(box(), { key: "Enter" });
    await waitFor(() => expect(onApply).toHaveBeenCalledWith({ toolbar: { ...NO_TOOLBAR_FILTERS, branch: "Kondapur" }, search: "", filters: [] }));
  });

  it("looks for an unknown word among positions when no name has it", async () => {
    post.mockImplementation((_url: string, body: { toolbar: { search?: string } }) => Promise.resolve({ data: { data: { count: body.toolbar.search ? 0 : 2 } } }));
    const { onApply } = mount();
    type("developers");
    expect(await screen.findByText("Matching employees: 2")).toBeTruthy();
    expect(screen.getByRole("listitem").textContent).toBe('Position contains developer');
    fireEvent.click(applyButton());
    await waitFor(() => expect(onApply.mock.calls[0][0].filters).toEqual([{ field: "designation", op: "contains", value: "developer" }]));
  });

  it("never leads to an empty table: it says that nobody matches", async () => {
    post.mockResolvedValue({ data: { data: { count: 0 } } });
    const { onApply, onClose } = mount();
    type("nobody like this");
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(await screen.findByText(/No employee matches this/)).toBeTruthy();
    expect(applyButton().disabled).toBe(true);
    expect(onApply).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("can still be applied when the count could not be checked", async () => {
    post.mockRejectedValue(new Error("offline"));
    const { onApply } = mount();
    type("active employees");
    expect(await screen.findByText(/could not be checked/)).toBeTruthy();
    fireEvent.click(applyButton());
    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
  });

  it("offers examples with this company's own department and location", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: "permanent employees in Mobile" }));
    expect((box() as HTMLTextAreaElement).value).toBe("permanent employees in Mobile");
    expect(screen.getByRole("button", { name: "active employees at Kondapur" })).toBeTruthy();
    expect(await screen.findByText("Department: Mobile")).toBeTruthy();
  });
});
