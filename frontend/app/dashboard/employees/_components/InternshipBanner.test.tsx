// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import InternshipBanner from "./InternshipBanner";

const state = vi.hoisted(() => ({
  canDecide: true,
  rows: [{ id: "1", employee_id: "IN1", full_name: "Test Intern", status: "overdue", end_date: "2026-12-01" }],
  convert: vi.fn(), end: vi.fn(), confirm: vi.fn(), showToast: vi.fn(),
}));

vi.mock("@/hooks/useInternship", () => ({
  useInternship: () => ({ canDecide: state.canDecide, rows: state.rows, isBusy: false, convert: state.convert, end: state.end, setPeriod: vi.fn() }),
}));
vi.mock("@/components/DialogProvider", () => ({ useConfirm: () => state.confirm }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: state.showToast }) }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_m, key) => String(vars?.[key] ?? "")) }));

beforeEach(() => {
  state.canDecide = true;
  state.convert.mockReset().mockResolvedValue({ isOk: true, message: "Converted to employee." });
  state.end.mockReset().mockResolvedValue({ isOk: true, message: "Internship ended." });
  state.confirm.mockReset().mockResolvedValue(true);
  state.showToast.mockReset();
});
afterEach(cleanup);

describe("InternshipBanner", () => {
  it("shows nothing to people who cannot decide", () => {
    state.canDecide = false;
    const { container } = render(<InternshipBanner />);
    expect(container.firstChild).toBeNull();
  });

  it("lists the intern with an Overdue warning and changes nothing until HR chooses", () => {
    render(<InternshipBanner />);
    expect(screen.getByText("Test Intern")).toBeTruthy();
    expect(screen.getByText("Overdue")).toBeTruthy();
    expect(state.convert).not.toHaveBeenCalled();
    expect(state.end).not.toHaveBeenCalled();
  });

  it("converts only after HR confirms", async () => {
    render(<InternshipBanner />);
    fireEvent.click(screen.getByRole("button", { name: "Convert to employee" }));
    await waitFor(() => expect(state.convert).toHaveBeenCalledWith("IN1"));
    expect(state.showToast).toHaveBeenCalledWith("Converted to employee.", "success");
  });

  it("does nothing when HR cancels the confirmation", async () => {
    state.confirm.mockResolvedValue(false);
    render(<InternshipBanner />);
    fireEvent.click(screen.getByRole("button", { name: "End internship" }));
    await waitFor(() => expect(state.confirm).toHaveBeenCalled());
    expect(state.end).not.toHaveBeenCalled();
  });
});
