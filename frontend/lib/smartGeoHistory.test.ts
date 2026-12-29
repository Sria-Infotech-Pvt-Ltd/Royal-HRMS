import { describe, expect, it } from "vitest";
import { buildDayBar, formatMinutes, isCurrentOrFutureMonth, shiftMonth } from "./smartGeoHistory";

describe("formatMinutes", () => {
  it("writes hours and minutes and never a negative", () => {
    expect(formatMinutes(480)).toBe("8h 00m");
    expect(formatMinutes(75)).toBe("1h 15m");
    expect(formatMinutes(15)).toBe("15m");
    expect(formatMinutes(-5)).toBe("0m");
  });
});

describe("shiftMonth", () => {
  it("rolls over the year in both directions", () => {
    expect(shiftMonth(2026, 1, -1)).toEqual({ year: 2025, month: 12 });
    expect(shiftMonth(2026, 12, 1)).toEqual({ year: 2027, month: 1 });
    expect(shiftMonth(2026, 6, 1)).toEqual({ year: 2026, month: 7 });
  });
});

describe("isCurrentOrFutureMonth", () => {
  const now = new Date(2026, 11, 24);
  it("blocks the current and later months only", () => {
    expect(isCurrentOrFutureMonth(2026, 12, now)).toBe(true);
    expect(isCurrentOrFutureMonth(2027, 1, now)).toBe(true);
    expect(isCurrentOrFutureMonth(2026, 11, now)).toBe(false);
  });
});

describe("buildDayBar", () => {
  const base = {
    summary: { firstCheckIn: "2026-12-22T09:00:00+05:30", lastCheckOut: "2026-12-22T18:00:00+05:30" },
    events: [],
    breaks: [{ breakNumber: 1, breakStart: "2026-12-22T12:00:00+05:30", breakEnd: "2026-12-22T13:00:00+05:30" }],
  };

  it("places a one-hour break inside a nine-hour day", () => {
    const bar = buildDayBar(base);
    expect(bar?.segments).toHaveLength(1);
    expect(bar?.segments[0].leftPercent).toBeCloseTo(33.33, 1);
    expect(bar?.segments[0].widthPercent).toBeCloseTo(11.11, 1);
  });

  it("falls back to the counted events when the summary has no first in or last out, and ignores repeated events", () => {
    const bar = buildDayBar({
      summary: { firstCheckIn: null, lastCheckOut: null }, breaks: [],
      events: [
        { eventTimestamp: "2026-12-22T09:00:00+05:30", countsInCalculation: true },
        { eventTimestamp: "2026-12-22T09:00:00+05:30", countsInCalculation: false },
        { eventTimestamp: "2026-12-22T17:00:00+05:30", countsInCalculation: true },
      ],
    });
    expect(bar?.startAt).toBe("2026-12-22T09:00:00+05:30");
    expect(bar?.endAt).toBe("2026-12-22T17:00:00+05:30");
  });

  it("draws nothing when there is no span, and keeps a very short break visible", () => {
    expect(buildDayBar({ summary: { firstCheckIn: "2026-12-22T09:00:00+05:30", lastCheckOut: null }, breaks: [], events: [] })).toBeNull();
    const tiny = buildDayBar({ ...base, breaks: [{ breakNumber: 1, breakStart: "2026-12-22T12:00:00+05:30", breakEnd: "2026-12-22T12:01:00+05:30" }] });
    expect(tiny?.segments[0].widthPercent).toBeGreaterThanOrEqual(0.8);
  });
});
