import { describe, expect, it } from "vitest";
import { buildCells, busiestDay, countsByDay, dayEvents, defaultDay, heatLevel, initialsOf, visibleEvents, type CalEvent } from "./teamCalendarModel";

const leave = (id: string, code: string, type: CalEvent["leave_type"], start: string, end: string): CalEvent => ({
  id, employee_name: `Person ${code}`, employee_code: code, leave_type: type, leave_type_display: type,
  start_date: start, end_date: end, total_days: 1,
});

// December 2026 starts on a Tuesday and has 31 days.
const EVENTS = [
  leave("1", "A", "casual", "2026-12-10", "2026-12-12"),
  leave("2", "B", "sick",   "2026-12-11", "2026-12-11"),
  leave("3", "C", "sick",   "2026-12-11", "2026-12-14"),
];

describe("buildCells", () => {
  it("pads the month to whole weeks, Sunday first", () => {
    const cells = buildCells(2026, 11);
    expect(cells.length % 7).toBe(0);
    expect(cells.slice(0, 3)).toEqual([null, null, 1]);       // Tuesday the 1st
    expect(cells.filter(Boolean).length).toBe(31);
  });
});

describe("counts and busiest day", () => {
  const counts = countsByDay(EVENTS, 2026, 11);
  it("counts people, not rows, on each day", () => {
    expect(counts[9]).toBe(1);     // 10 Dec
    expect(counts[10]).toBe(3);    // 11 Dec
    expect(counts[13]).toBe(1);    // 14 Dec
    expect(counts[14]).toBe(0);
  });
  it("finds the busiest day, or none", () => {
    expect(busiestDay(counts)).toEqual({ day: 11, count: 3 });
    expect(busiestDay([0, 0, 0])).toBeNull();
  });
  it("takes the earliest day on a tie", () => {
    expect(busiestDay([0, 2, 2])).toEqual({ day: 2, count: 2 });
  });
  it("counts one person once even with two overlapping leaves", () => {
    const twice = [leave("x", "A", "casual", "2026-12-01", "2026-12-02"), leave("y", "A", "sick", "2026-12-02", "2026-12-03")];
    expect(countsByDay(twice, 2026, 11)[1]).toBe(1);
  });
});

describe("heatLevel", () => {
  it("tints by share of the busiest day", () => {
    expect([0, 1, 2, 3].map(count => heatLevel(count, 3))).toEqual([0, 1, 2, 3]);
    expect(heatLevel(2, 0)).toBe(0);
  });
});

describe("defaultDay", () => {
  const counts = countsByDay(EVENTS, 2026, 11);
  it("is today when today is in the month", () => expect(defaultDay(counts, 2026, 11, "2026-12-11")).toBe("2026-12-11"));
  it("is the first day with leave in another month", () => expect(defaultDay(counts, 2026, 11, "2026-11-20")).toBe("2026-12-10"));
  it("is the 1st when nobody is away", () => expect(defaultDay(new Array(31).fill(0), 2026, 11, "2027-01-05")).toBe("2026-12-01"));
});

describe("filters and helpers", () => {
  it("hides the types the person switched off", () => {
    expect(visibleEvents(EVENTS, new Set(["sick"])).map(event => event.id)).toEqual(["1"]);
    expect(visibleEvents(EVENTS, new Set())).toBe(EVENTS);
  });
  it("finds who is away on a day", () => expect(dayEvents(EVENTS, "2026-12-12").map(event => event.id)).toEqual(["1", "3"]));
  it("makes initials", () => {
    expect(initialsOf("Asha Rao")).toBe("AR");
    expect(initialsOf("")).toBe("?");
  });
});
