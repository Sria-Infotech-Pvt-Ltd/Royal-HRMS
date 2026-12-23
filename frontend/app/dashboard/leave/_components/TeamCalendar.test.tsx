// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { CalEvent } from "./teamCalendarModel";

let events: CalEvent[] = [];
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: events, loading: false, error: null, refetch: vi.fn() }) }));

vi.mock("@/hooks/useCalendarExtras", () => ({ useCalendarExtras: () => ({ holidays: [], birthdays: [] }) }));
vi.mock("@/hooks/useBirthdayWish", () => ({ useBirthdayWish: () => ({ hasSent: () => false, send: vi.fn(), isSending: false }) }));

import TeamCalendar from "./TeamCalendar";

const leave = (id: string, name: string, type: CalEvent["leave_type"], start: string, end: string, days: number): CalEvent => ({
  id, employee_name: name, employee_code: id, leave_type: type, leave_type_display: type === "sick" ? "Sick Leave" : "Casual Leave",
  start_date: start, end_date: end, total_days: days,
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 11, 10, 0));                 // Friday 11 Dec 2026
  events = [
    leave("1", "Asha Rao",   "casual", "2026-12-10", "2026-12-12", 3),
    leave("2", "Ravi Kumar", "sick",   "2026-12-11", "2026-12-11", 1),
  ];
});
afterEach(() => { vi.useRealTimers(); cleanup(); });

describe("Team calendar", () => {
  it("opens on today and lists who is away that day", () => {
    render(<TeamCalendar />);
    expect(screen.getByRole("button", { name: /11 December, 2 on leave/ }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getAllByText("Asha Rao").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Ravi Kumar").length).toBeGreaterThan(0);
  });

  it("shows the month's totals and its busiest day", () => {
    render(<TeamCalendar />);
    expect(screen.getByText("People away").nextSibling?.textContent).toBe("2");
    expect(screen.getByText("Leave days").nextSibling?.textContent).toBe("4");
    expect(screen.getByText(/Fri, 11 December/)).toBeTruthy();
  });

  it("switches the details to the day you click, and says so when nobody is away", () => {
    render(<TeamCalendar />);
    fireEvent.click(screen.getByRole("button", { name: /10 December, 1 on leave/ }));
    const dayList = document.querySelector(".tc-side .tc-people");                // the side panel lists the picked day
    expect(dayList?.textContent).toContain("Asha Rao");
    expect(dayList?.textContent).not.toContain("Ravi Kumar");
    fireEvent.click(screen.getByRole("button", { name: "20 December" }));
    expect(screen.getByText(/Nobody is away on/)).toBeTruthy();
  });

  it("hides a leave type when its chip is switched off", () => {
    render(<TeamCalendar />);
    fireEvent.click(screen.getByRole("button", { name: "Sick Leave" }));
    expect(screen.queryAllByText("Ravi Kumar").length).toBe(0);
    expect(screen.getAllByText("Asha Rao").length).toBeGreaterThan(0);
  });

  it("says so when the month has no approved leave", () => {
    events = [];
    render(<TeamCalendar />);
    expect(screen.getByText(/No approved leaves for December 2026/)).toBeTruthy();
  });
});
