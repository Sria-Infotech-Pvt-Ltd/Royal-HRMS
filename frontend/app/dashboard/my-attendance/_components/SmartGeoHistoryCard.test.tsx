// @vitest-environment jsdom
// The employee's Smart Geo history: nothing when Smart Geo is off, one row per day with the break count, and every arrival and departure of an opened day.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SmartGeoHistoryDay, SmartGeoHistoryMonth } from "@/types/smartGeoHistory";
import SmartGeoHistoryCard from "./SmartGeoHistoryCard";

const monthHook = vi.fn();
const dayHook = vi.fn();
vi.mock("@/hooks/useSmartGeoHistory", () => ({
  useMySmartGeoHistoryMonth: (...args: unknown[]) => monthHook(...args),
  useMySmartGeoHistoryDay: (...args: unknown[]) => dayHook(...args),
}));

afterEach(cleanup);

const MONTH: SmartGeoHistoryMonth = {
  year: 2026, month: 12, timezone: "Asia/Kolkata",
  days: [{
    date: "2026-12-22", firstCheckIn: "2026-12-22T09:00:00+05:30", lastCheckOut: "2026-12-22T18:00:00+05:30", totalDurationMinutes: 540,
    totalBreakMinutes: 60, totalBreakSeconds: 3600, netWorkingMinutes: 540, netWorkingSeconds: 32400, presenceMinutes: 480, breakCount: 2, arrivalCount: 3, departureCount: 3, status: "COMPLETED",
    verificationStatus: "VERIFIED", isProvisional: false, issues: [], reviewReasons: [], dailyVerificationMissing: false,
  }],
  totals: { daysWithData: 1, totalNetWorkingMinutes: 540, totalBreakMinutes: 60, totalNetWorkingSeconds: 32400, totalBreakSeconds: 3600 },
};

const DAY: SmartGeoHistoryDay = {
  date: "2026-12-22", hasData: true, isProvisional: false,
  summary: { firstCheckIn: "2026-12-22T09:00:00+05:30", lastCheckOut: "2026-12-22T18:00:00+05:30", totalDurationMinutes: 540, totalBreakMinutes: 60, netWorkingMinutes: 540, presenceMinutes: 480, breakCount: 2, arrivalCount: 3, departureCount: 3, status: "COMPLETED", reviewRequired: false, reviewReasons: [], dailyVerificationMissing: false, issues: [], rejectedEventCount: 0 },
  breaks: [{ breakNumber: 1, breakStart: "2026-12-22T12:00:00+05:30", breakEnd: "2026-12-22T12:45:00+05:30", durationMinutes: 45, durationSeconds: 2700, status: "COMPLETED" }],
  events: [
    { id: "a", eventType: "CHECK_IN", eventTimestamp: "2026-12-22T09:00:00+05:30", eventSource: "GEOFENCE_TRANSITION", eventStatus: "FLAGGED", verificationStatus: "UNVERIFIED", branch: { id: "1", name: "Kondapur" }, receivedAt: "2026-12-22T09:00:02+05:30", countsInCalculation: true },
    { id: "b", eventType: "CHECK_IN", eventTimestamp: "2026-12-22T09:00:00+05:30", eventSource: "BOOT_RECONCILIATION", eventStatus: "ACCEPTED", verificationStatus: "UNVERIFIED", branch: { id: "1", name: "Kondapur" }, receivedAt: "2026-12-22T09:00:03+05:30", countsInCalculation: false },
    { id: "c", eventType: "CHECK_OUT", eventTimestamp: "2026-12-22T18:00:00+05:30", eventSource: "GEOFENCE_TRANSITION", eventStatus: "ACCEPTED", verificationStatus: "UNVERIFIED", branch: { id: "1", name: "Kondapur" }, receivedAt: "2026-12-22T18:00:02+05:30", countsInCalculation: true },
  ],
  officialAttendanceNotice: "This is evidence only.",
};

beforeEach(() => {
  monthHook.mockReturnValue({ isEnabled: true, month: MONTH, loading: false, error: null, refetch: vi.fn() });
  dayHook.mockReturnValue({ day: DAY, loading: false, error: null, refetch: vi.fn() });
});

describe("SmartGeoHistoryCard", () => {
  it("renders nothing when Smart Geo is not on for the employee", () => {
    monthHook.mockReturnValue({ isEnabled: false, month: null, loading: false, error: null, refetch: vi.fn() });
    const { container } = render(<SmartGeoHistoryCard />);
    expect(container.innerHTML).toBe("");
  });

  it("shows one row per day with the number of breaks and the net time", () => {
    render(<SmartGeoHistoryCard />);
    expect(screen.getByText("9h 00m", { selector: "td" })).toBeTruthy();   // breaks are inside the net time
    expect(screen.getByText("Breaks are included in your working hours.")).toBeTruthy();
    expect(screen.getByText("2", { selector: "td" })).toBeTruthy();
    expect(screen.getAllByText("3", { selector: "td" })).toHaveLength(2); // arrivals and departures of the day
    expect(screen.getAllByText("Completed").length).toBeGreaterThan(0);
  });

  it("opens the newest day by default, like the phone, and lists every arrival and departure, marking a repeated one as not counted", () => {
    render(<SmartGeoHistoryCard />);
    expect(screen.getAllByText("Office arrival")).toHaveLength(2);
    expect(screen.getByText("Office departure")).toBeTruthy();
    expect(screen.getByText("Repeated, not counted")).toBeTruthy();
    expect(screen.getByText("Flagged")).toBeTruthy();
    expect(screen.getByText("This is evidence only.")).toBeTruthy();
  });

  it("lets the person close the open day and open it again", () => {
    render(<SmartGeoHistoryCard />);
    fireEvent.click(screen.getByRole("button", { name: /Details/ }));
    expect(screen.queryByText("Every arrival and departure")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Details/ }));
    expect(screen.getByText("Every arrival and departure")).toBeTruthy();
  });

  it("shows the verification warning and the not-over-yet note, as the phone does", () => {
    dayHook.mockReturnValue({ day: { ...DAY, isProvisional: true, summary: { ...DAY.summary, status: "PENDING_VERIFICATION", reviewRequired: true } }, loading: false, error: null, refetch: vi.fn() });
    render(<SmartGeoHistoryCard />);
    expect(screen.getByText("This day needs verification. Official net working hours are not final.")).toBeTruthy();
    expect(screen.getByText("This day is not over yet: the totals will still change.")).toBeTruthy();
  });

  it("shows a calm note, not a warning, when only the Smart Geo daily check is missing", () => {
    dayHook.mockReturnValue({ day: { ...DAY, summary: { ...DAY.summary, dailyVerificationMissing: true } }, loading: false, error: null, refetch: vi.fn() });
    render(<SmartGeoHistoryCard />);
    expect(screen.getByText("Smart Geo daily face check not done. Your official attendance is not affected.")).toBeTruthy();
    expect(screen.queryByText("This day needs verification. Official net working hours are not final.")).toBeNull();
  });

  it("says nothing was recorded, not an absence, for an empty month", () => {
    monthHook.mockReturnValue({ isEnabled: true, month: { ...MONTH, days: [] }, loading: false, error: null, refetch: vi.fn() });
    render(<SmartGeoHistoryCard />);
    expect(screen.getByText("Nothing was recorded for this month. That is not an absence.")).toBeTruthy();
  });
});
