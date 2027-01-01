// @vitest-environment jsdom
// Settings -> Smart Geo -> Live mode: the switch is blocked until Smart Geo and the face check are ready, turning it on or off needs a reason,
// the stop button asks for a reason, and a refusal shows the plain no-access notice.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SmartGeoLiveSettings } from "@/types/smartGeo";

const live = {
  settings: null as SmartGeoLiveSettings | null, loading: false, error: null as string | null, status: null as number | null, isBusy: false,
  setLiveEnabled: vi.fn(), stopLive: vi.fn(), setEmployeeMode: vi.fn(),
};
vi.mock("@/hooks/useSmartGeoLive", () => ({ useSmartGeoLive: () => live, useSmartGeoLiveList: () => ({ page: null, loading: false, error: null, refetch: vi.fn() }) }));
vi.mock("@/hooks/useSmartGeoEmployees", () => ({ useSmartGeoEmployees: () => ({ page: null, loading: false, error: null, refetch: vi.fn() }) }));

import LiveModeScreen from "./LiveModeScreen";

beforeEach(() => {
  Object.assign(live, { settings: { featureEnabled: true, liveEnabled: false, faceCoversAuto: true, readyForLive: false }, status: null, isBusy: false });
  live.setLiveEnabled.mockReset().mockResolvedValue(true);
  live.stopLive.mockReset().mockResolvedValue(true);
});
afterEach(cleanup);

describe("LiveModeScreen", () => {
  it("shows the no-access notice when the server refuses", () => {
    live.status = 403;
    render(<LiveModeScreen />);
    expect(screen.getByRole("alert").textContent).toContain("You do not have access to Smart Geo");
  });

  it("blocks the switch and says why when the face check does not cover Smart Geo", () => {
    live.settings = { featureEnabled: true, liveEnabled: false, faceCoversAuto: false, readyForLive: false };
    render(<LiveModeScreen />);
    expect((screen.getByRole("switch", { name: "Live mode for the company" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/face check must cover Smart Geo first/)).toBeTruthy();
  });

  it("asks for a reason before live mode is turned on or off", () => {
    render(<LiveModeScreen />);
    fireEvent.click(screen.getByRole("switch", { name: "Live mode for the company" }));
    const confirm = screen.getByRole("button", { name: "Turn on live mode" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/^Reason/), { target: { value: "Pilot with two people" } });
    fireEvent.click(confirm);
    expect(live.setLiveEnabled).toHaveBeenCalledWith(true, "Pilot with two people");
    cleanup();
    live.settings = { featureEnabled: true, liveEnabled: true, faceCoversAuto: true, readyForLive: true };
    render(<LiveModeScreen />);
    fireEvent.click(screen.getByRole("switch", { name: "Live mode for the company" }));
    fireEvent.change(screen.getByLabelText(/^Reason/), { target: { value: "Pausing the pilot" } });
    fireEvent.click(screen.getByRole("button", { name: "Turn off live mode" }));
    expect(live.setLiveEnabled).toHaveBeenCalledWith(false, "Pausing the pilot");
  });

  it("the emergency stop is only available while live mode is on and asks for a reason", () => {
    render(<LiveModeScreen />);
    expect((screen.getByRole("button", { name: /Emergency stop/ }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    live.settings = { featureEnabled: true, liveEnabled: true, faceCoversAuto: true, readyForLive: true };
    render(<LiveModeScreen />);
    fireEvent.click(screen.getByRole("button", { name: /Emergency stop/ }));
    fireEvent.change(screen.getByLabelText(/^Reason/), { target: { value: "Wrong office hours" } });
    fireEvent.click(screen.getByRole("button", { name: "Stop live mode" }));
    expect(live.stopLive).toHaveBeenCalledWith("Wrong office hours");
  });
});
