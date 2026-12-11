import { describe, expect, it } from "vitest";
import { day, internalLine, line, weekView, DATES } from "@/components/timesheet/fixtures";
import { toGridLines } from "@/lib/timesheet";
import { clearHours, copyLastWeek, dayState, fillWorkingDays, punchedHours, fillFromPunches } from "./timesheetTools";

const days = DATES.map((_, index) => day(index));
const grid = () => toGridLines([line(), internalLine()]);
const hoursOf = (lines: ReturnType<typeof grid>, key: string, index: number) => lines.find(l => l.key === key)?.cells[DATES[index]]?.hours ?? "";

describe("punchedHours", () => {
  it("rounds punch minutes to the nearest quarter hour", () => {
    expect(punchedHours(day(0, { attendance_minutes: 492 }))).toBe(8.25);   // 8h 12m
    expect(punchedHours(day(0, { attendance_minutes: 0 }))).toBe(0);
  });
});

describe("fillFromPunches", () => {
  it("fills empty open days with the punched hours", () => {
    const punched = days.map((d, i) => (i < 5 ? { ...d, attendance_minutes: 480 } : d));
    const result = fillFromPunches(grid(), punched, "L2");
    expect(hoursOf(result, "L2", 0)).toBe("8");
    expect(hoursOf(result, "L2", 5)).toBe("");
  });

  it("only adds what other lines do not already cover, and never overwrites typed hours", () => {
    const lines = grid();
    lines[0].cells[DATES[0]] = { hours: "5", note: "" };
    lines[1].cells[DATES[1]] = { hours: "2", note: "" };
    const punched = days.map(d => ({ ...d, attendance_minutes: 480 }));
    const result = fillFromPunches(lines, punched, "L2");
    expect(hoursOf(result, "L2", 0)).toBe("3");     // 8 punched - 5 on Alpha
    expect(hoursOf(result, "L2", 1)).toBe("2");     // typed hours stay
  });

  it("skips days in the future and days the person was not employed", () => {
    const punched = [day(0, { attendance_minutes: 480, is_future: true }), day(1, { attendance_minutes: 480, is_employed: false })];
    const result = fillFromPunches(grid(), punched, "L2");
    expect(hoursOf(result, "L2", 0)).toBe("");
    expect(hoursOf(result, "L2", 1)).toBe("");
  });
});

describe("fillWorkingDays", () => {
  it("fills Monday to Friday only, leaving weekly offs, holidays and leave empty", () => {
    const withHoliday = days.map((d, i) => (i === 2 ? { ...d, status: "holiday" as const } : i === 3 ? { ...d, status: "on_leave" as const } : d));
    const result = fillWorkingDays(grid(), withHoliday, "L1", 8);
    expect([0, 1, 2, 3, 4, 5, 6].map(i => hoursOf(result, "L1", i))).toEqual(["8", "8", "", "", "8", "", ""]);
  });

  it("tops up to the amount rather than adding on top of other lines", () => {
    const lines = grid();
    lines[0].cells[DATES[0]] = { hours: "3", note: "" };
    expect(hoursOf(fillWorkingDays(lines, days, "L2", 8), "L2", 0)).toBe("5");
  });
});

describe("copyLastWeek", () => {
  const previous = weekView({
    lines: [line({ entries: { "2026-11-02": { hours: "6.00", note: "x" }, "2026-11-04": { hours: "2.50", note: "" } } }), internalLine({ entries: { "2026-11-03": { hours: "1.00", note: "" } } })],
    days: ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08"].map((date, i) => ({ ...day(i), date })),
  });

  it("copies hours by weekday, project by project, without notes", () => {
    const { lines, filled } = copyLastWeek(grid(), days, previous);
    expect(filled).toBe(3);
    expect(hoursOf(lines, "L2", 1)).toBe("1");
  });
});

describe("clearHours and dayState", () => {
  it("clears hours but keeps notes", () => {
    const lines = grid();
    lines[0].cells[DATES[0]] = { hours: "4", note: "api" };
    expect(clearHours(lines)[0].cells[DATES[0]]).toEqual({ hours: "", note: "api" });
  });

  it("reads a day against the expected 8 hours", () => {
    const limits = weekView().limits;
    expect(dayState(days[0], 0, limits)).toBe("empty");
    expect(dayState(days[0], 4, limits)).toBe("under");
    expect(dayState(days[0], 8, limits)).toBe("ok");
    expect(dayState(days[0], 13, limits)).toBe("over");
    expect(dayState(days[0], 25, limits)).toBe("too_much");
    expect(dayState(days[5], 0, limits)).toBe("off");
  });
});
