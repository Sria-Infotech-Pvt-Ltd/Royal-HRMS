// @vitest-environment jsdom
// While HR has paused attendance for the employee, both punch buttons are switched off and say why; otherwise they work as before.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

let isBlocked = false;
let isClockedIn = false;
vi.mock("@/hooks/useMyAttendanceRequirements", () => ({
  useMyAttendanceRequirements: () => ({ items: [], todo: [], isBlocked, hasWarning: false, blockingLabels: isBlocked ? ["Profile photo"] : [], loading: false, refetch: vi.fn() }),
}));
vi.mock("@/hooks/usePunchFlow", () => ({
  usePunchFlow: () => ({
    session: { is_day_complete: false, punches: [], session_seconds: 0, total_seconds: 0 }, isLoading: false, isPunching: false, isLocating: false,
    isClockedIn, isBusy: false, isLockedOut: false, lockoutSecondsRemaining: 0, handlePunch: vi.fn(), faceModal: { isOpen: false, onCaptured: vi.fn(), onClose: vi.fn() },
  }),
}));
vi.mock("@/hooks/useTodayAttendanceMode", () => ({ useTodayAttendanceMode: () => "office" }));
vi.mock("@/components/FaceVerificationModal", () => ({ default: () => null }));
vi.mock("@/app/dashboard/my-attendance/_components/CorrectionModal", () => ({ default: () => null }));

import ClockInButton from "@/components/ClockInButton";
import ClockWidget from "@/app/dashboard/my-attendance/_components/ClockWidget";

afterEach(() => { cleanup(); isClockedIn = false; });

describe("punch buttons while attendance is paused", () => {
  it("clock-OUT stays enabled for someone already clocked in, on every punch button", () => {
    isBlocked = true;
    isClockedIn = true;
    render(<ClockWidget />);
    expect((screen.getByRole("button", { name: /Punch Out/ }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByText(/Clock-in is paused/)).toBeNull();
    cleanup();
    render(<ClockInButton />);
    expect((screen.getByRole("button", { name: /Punch Out/ }) as HTMLButtonElement).disabled).toBe(false);
    cleanup();
    render(<ClockInButton variant="ess" />);
    expect((screen.getByRole("button", { name: "Punch out" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("the My Attendance clock is disabled and explains why", () => {
    isBlocked = true;
    render(<ClockWidget />);
    expect((screen.getByRole("button", { name: /Punch In/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Clock-in is paused until you finish: Profile photo/)).toBeTruthy();
  });

  it("the dashboard button (both looks) is disabled too", () => {
    isBlocked = true;
    render(<ClockInButton />);
    expect((screen.getByRole("button", { name: /Punch In/ }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    render(<ClockInButton variant="ess" />);
    const button = screen.getByRole("button", { name: "Punch in" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toContain("Profile photo");
  });

  it("nothing changes when attendance is not paused", () => {
    isBlocked = false;
    render(<ClockWidget />);
    expect((screen.getByRole("button", { name: /Punch In/ }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByText(/Clock-in is paused/)).toBeNull();
  });
});
