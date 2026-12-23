// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("@/hooks/useBirthdayWish", () => ({ useBirthdayWish: () => ({ hasSent: () => false, send: vi.fn(), isSending: false }) }));

import TeamCalendarDayExtras from "./TeamCalendarDayExtras";

afterEach(cleanup);

const holidays = [{ id: "h1", name: "Christmas Day", date: "2026-12-25" }];
const birthdays = [{ employee_id: "E1", full_name: "Asha Rao", date: "2026-12-30" }];

describe("Team calendar: holidays and birthdays of the picked day", () => {
  it("shows a holiday", () => {
    render(<TeamCalendarDayExtras selectedIso="2026-12-25" todayIso="2026-12-23" holidays={holidays} birthdays={birthdays} />);
    expect(screen.getByText("Christmas Day")).toBeTruthy();
    expect(screen.queryByText(/birthday/)).toBeNull();
  });

  it("offers to send wishes for a birthday within a week", () => {
    render(<TeamCalendarDayExtras selectedIso="2026-12-30" todayIso="2026-12-23" holidays={holidays} birthdays={birthdays} />);
    expect(screen.getByText("Asha Rao's birthday")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Send your wishes/ })).toBeTruthy();
  });

  it("only lists a birthday that is further away", () => {
    render(<TeamCalendarDayExtras selectedIso="2026-12-30" todayIso="2026-12-10" holidays={holidays} birthdays={birthdays} />);
    expect(screen.getByText("Asha Rao's birthday")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Send your wishes/ })).toBeNull();
  });

  it("renders nothing on an ordinary day", () => {
    const { container } = render(<TeamCalendarDayExtras selectedIso="2026-12-20" todayIso="2026-12-23" holidays={holidays} birthdays={birthdays} />);
    expect(container.textContent).toBe("");
  });
});
