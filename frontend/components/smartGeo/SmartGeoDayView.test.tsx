// @vitest-environment jsdom
// The Smart Geo day view: the six figures, every stay, the empty day, and the server's own note about official attendance.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { SmartGeoDay } from "@/types/smartGeo";
import { formatSeconds } from "@/lib/smartGeoDay";
import SmartGeoDayView from "./SmartGeoDayView";

afterEach(cleanup);

const NOTE = "This is evidence only. It does not change your official attendance.";

const DAY: SmartGeoDay = {
  workingDate: "2026-12-20", hasData: true, status: "COMPLETED_OBSERVED", reviewRequired: false, currentState: "OUTSIDE",
  firstInAt: "2026-12-20T03:20:00Z", lastOutAt: "2026-12-20T12:30:00Z", timesIn: 3, timesOut: 3,
  periods: [
    { kind: "INSIDE", startAt: "2026-12-20T03:20:00Z", endAt: "2026-12-20T05:30:00Z", seconds: 7800, confidence: "CONFIRMED", isOpen: false },
    { kind: "OUTSIDE", startAt: "2026-12-20T05:30:00Z", endAt: "2026-12-20T05:45:00Z", seconds: 900, confidence: "CONFIRMED", isOpen: false },
    { kind: "INSIDE", startAt: "2026-12-20T05:45:00Z", endAt: null, seconds: 600, confidence: "VERIFIED", isOpen: true },
  ],
  totals: { confirmedSeconds: 27900, observedSeconds: 0, unverifiedSeconds: 0, outsideSeconds: 4500 },
  officialAttendanceNotice: NOTE,
};

describe("formatSeconds", () => {
  it("writes hours and minutes, and never a negative", () => {
    expect(formatSeconds(27900)).toBe("7h 45m");
    expect(formatSeconds(900)).toBe("15m");
    expect(formatSeconds(30)).toBe("0m");
    expect(formatSeconds(-5)).toBe("0m");
  });
});

describe("SmartGeoDayView", () => {
  it("shows times in and out, the totals and the server's note", () => {
    render(<SmartGeoDayView day={DAY} isLoading={false} hasError={false} />);
    expect(screen.getByText("Times in").nextSibling?.textContent).toBe("3");
    expect(screen.getByText("Times out").nextSibling?.textContent).toBe("3");
    expect(screen.getByText("Time inside").nextSibling?.textContent).toBe("7h 45m");
    expect(screen.getByText("Time outside").nextSibling?.textContent).toBe("1h 15m");
    expect(screen.getByText(NOTE)).toBeTruthy();
  });

  it("lists each stay and marks the one that has not ended", () => {
    render(<SmartGeoDayView day={DAY} isLoading={false} hasError={false} />);
    expect(screen.getAllByText("Inside")).toHaveLength(2);
    expect(screen.getAllByText("Outside")).toHaveLength(1);
    expect(screen.getByText("Now")).toBeTruthy();
  });

  it("says an empty day is not an absence", () => {
    render(<SmartGeoDayView day={{ ...DAY, hasData: false, periods: [] }} isLoading={false} hasError={false} />);
    expect(screen.getByText(/not an absence/)).toBeTruthy();
  });

  it("shows loading and error states", () => {
    const { rerender } = render(<SmartGeoDayView day={null} isLoading hasError={false} />);
    expect(screen.getByText("Loading…")).toBeTruthy();
    rerender(<SmartGeoDayView day={null} isLoading={false} hasError />);
    expect(screen.getByRole("alert").textContent).toBe("Could not load this day.");
  });
});
