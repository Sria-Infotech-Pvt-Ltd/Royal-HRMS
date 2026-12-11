// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { currentMonday, addDays } from "@/lib/timesheet";
import TimesheetMissingPanel from "./TimesheetMissingPanel";

const requested: string[] = [];
let state: { page: unknown; loading: boolean; error: string | null } = { page: null, loading: false, error: null };
vi.mock("@/hooks/useTimesheetMissing", () => ({
  useTimesheetMissing: (week: string, pageNumber: number) => { requested.push(`${week}|${pageNumber}`); return state; },
}));

afterEach(() => { cleanup(); requested.length = 0; });

const person = (id: string, name: string) => ({ id, name, employee_id: `E${id}` });

describe("TimesheetMissingPanel", () => {
  it("starts on last week, lists who is missing with their state and overdue flag", () => {
    state = { loading: false, error: null, page: { count: 2, page: 1, page_size: 20, total_pages: 1, week_start: "x", results: [
      { employee: person("1", "Asha Rao"), branch: "Kondapur", state: "not_started", is_overdue: true },
      { employee: person("2", "Ravi Kumar"), branch: "", state: "draft", is_overdue: false },
    ] } };
    render(<TimesheetMissingPanel />);
    expect(requested[0]).toBe(`${addDays(currentMonday(), -7)}|1`);
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText("Not started")).toBeTruthy();
    expect(screen.getByText("Draft only")).toBeTruthy();
    expect(screen.getByText("Overdue")).toBeTruthy();
    expect(screen.getByText("Due Friday")).toBeTruthy();
    expect(screen.getByText("2 not submitted")).toBeTruthy();
  });

  it("asks for this week when chosen, and says so when nobody is missing", () => {
    state = { loading: false, error: null, page: { count: 0, page: 1, page_size: 20, total_pages: 1, week_start: "x", results: [] } };
    render(<TimesheetMissingPanel />);
    fireEvent.click(screen.getByRole("button", { name: "This week" }));
    expect(requested[requested.length - 1]).toBe(`${currentMonday()}|1`);
    expect(screen.getByText("Everyone has submitted.")).toBeTruthy();
  });

  it("shows a refusal or failure as an alert", () => {
    state = { loading: false, error: "You do not have access to this list.", page: null };
    render(<TimesheetMissingPanel />);
    expect(screen.getByRole("alert").textContent).toContain("You do not have access");
  });
});
