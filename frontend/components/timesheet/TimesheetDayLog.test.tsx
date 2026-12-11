// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { DATES, day, internalLine } from "@/components/timesheet/fixtures";
import { toGridLines } from "@/lib/timesheet";
import TimesheetDayLog from "./TimesheetDayLog";

afterEach(cleanup);

const days = [day(0, { first_in: "09:00", last_out: "18:00", attendance_minutes: 480, break_minutes: 60 }), ...[1, 2, 3, 4, 5, 6].map(index => day(index))];

function mount(over: { isReadOnly?: boolean } = {}) {
  const handlers = { onHoursChange: vi.fn(), onNoteChange: vi.fn(), onFillRest: vi.fn() };
  render(<TimesheetDayLog days={days} lines={toGridLines([internalLine()])} isReadOnly={over.isReadOnly ?? false} maxNoteLength={500} {...handlers} />);
  return handlers;
}

describe("TimesheetDayLog", () => {
  it("shows clock in, lunch, clock out and net hours for the selected day", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: /Mon/ }));
    expect(screen.getByText("09:00")).toBeTruthy();
    expect(screen.getByText("18:00")).toBeTruthy();
    expect(screen.getByText(/60 min deducted/)).toBeTruthy();
    expect(screen.getByText(/8h 00m/)).toBeTruthy();
  });

  it("offers to fill the unlogged rest of the worked time, and records a task note", () => {
    const { onFillRest, onNoteChange } = mount();
    fireEvent.click(screen.getByRole("button", { name: /Mon/ }));
    fireEvent.click(screen.getByRole("button", { name: /Fill the rest/ }));
    expect(onFillRest).toHaveBeenCalledWith(expect.any(String), DATES[0], 8);
    fireEvent.change(screen.getByLabelText(`Internal / Non-project work note on ${DATES[0]}`), { target: { value: "Reviewed offers" } });
    expect(onNoteChange).toHaveBeenCalledWith(expect.any(String), DATES[0], "Reviewed offers");
  });

  it("is read only for someone else's workspace and says so when there were no punches", () => {
    mount({ isReadOnly: true });
    fireEvent.click(screen.getByRole("button", { name: /Tue/ }));
    expect(screen.getByText("No punches on this day.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Fill the rest/ })).toBeNull();
  });
});
