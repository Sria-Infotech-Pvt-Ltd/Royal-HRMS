// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import TimesheetHistoryList from "./TimesheetHistoryList";

const row = (id: string, week_start: string, status: string) => ({
  id, employee: { id: "1", name: "A", employee_id: "E1" }, week_start, week_end: week_start, status, is_late: false, total_hours: "40.00", billable_hours: "32.00",
  attendance_hours: "40.00", submitted_at: "2026-11-13T10:00:00Z", decided_at: status === "approved" ? "2026-11-16T10:00:00Z" : null, approver: "Priya", return_reason: "", can_decide: false,
});
vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({ loading: false, data: { results: [row("a", "2026-11-02", "approved"), row("b", "2026-11-09", "submitted"), row("c", "2026-11-16", "approved")] } }),
}));

afterEach(cleanup);

describe("TimesheetHistoryList", () => {
  it("lists every week and filters down to the approved ones", () => {
    render(<TimesheetHistoryList onOpen={() => undefined} />);
    expect(screen.getAllByRole("button", { name: /: Open$/ })).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Approved" }));
    expect(screen.getAllByRole("button", { name: /: Open$/ })).toHaveLength(2);
  });

  it("opens the chosen week", () => {
    const onOpen = vi.fn();
    render(<TimesheetHistoryList onOpen={onOpen} />);
    fireEvent.click(screen.getAllByRole("button", { name: /: Open$/ })[1]);
    expect(onOpen).toHaveBeenCalledWith("2026-11-09");
  });
});
