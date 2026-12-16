// @vitest-environment jsdom
// Settings -> Attendance Rules -> Face ID upgrades: the four switches change only the draft (the page's Save All sends
// it); the server face check is not offered, only its effective mode and override notes; a switch forced by the app
// build is fixed; a change that turns a check off shows the required reason field; read-only view.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminSwitches } from "@/hooks/useAdminSwitches";
import type { FaceCaptureSwitchesAdmin } from "@/types/featureSwitches";

const change = vi.fn();
const save = vi.fn();

import FaceUpgradeSwitchesCard from "./FaceUpgradeSwitchesCard";

const BASE: FaceCaptureSwitchesAdmin = {
  hd_camera: false, roi_detect: false, pixel_gate: false, auto_zoom: true,
  server_check: "off", server_check_available: true, server_check_unavailable_reason: "",
  server_check_effective: "off", server_check_overridden_by_server: false,
};

const setReason = vi.fn();

function switches(values: FaceCaptureSwitchesAdmin, canEdit = true, needsReason = false): AdminSwitches<FaceCaptureSwitchesAdmin> {
  return {
    saved: values, draft: values, loading: false, error: null, canEdit, isDirty: needsReason, isSaving: false,
    change, discard: vi.fn(), save, needsReason, reason: "", setReason,
  };
}

beforeEach(() => { change.mockReset(); save.mockReset(); setReason.mockReset(); });
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

const isDisabled = (element: HTMLElement) => element.hasAttribute("disabled");

describe("FaceUpgradeSwitchesCard", () => {
  it("shows each switch's state and a click changes only the draft", () => {
    render(<FaceUpgradeSwitchesCard switches={switches(BASE)} />);
    expect(screen.getByRole("switch", { name: "Auto-zoom preview" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("switch", { name: "HD camera" }));
    expect(change).toHaveBeenCalledWith({ hd_camera: true });
    expect(save).not.toHaveBeenCalled();
  });

  it("does not offer the server face check", () => {
    render(<FaceUpgradeSwitchesCard switches={switches(BASE)} />);
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getAllByRole("switch")).toHaveLength(4);
  });

  it("shows the server check mode in effect and why the server decides it", () => {
    render(<FaceUpgradeSwitchesCard switches={switches({ ...BASE, server_check_effective: "record" })} />);
    expect(screen.getByText("Server face check: Record only")).toBeTruthy();
    expect(screen.queryByText(/Overridden on the server/)).toBeNull();
    cleanup();
    render(<FaceUpgradeSwitchesCard switches={switches({
      ...BASE, server_check_effective: "enforce", server_check_overridden_by_server: true, server_check_override_invalid: "",
    })} />);
    expect(screen.getByText("Server face check: Enforced")).toBeTruthy();
    expect(screen.getByText(/Overridden on the server \(FACE_SERVER_CROP_CHECK\)/)).toBeTruthy();
    expect(screen.queryByText("Server override value is invalid and is ignored")).toBeNull();
  });

  it("says when the server override value is invalid", () => {
    render(<FaceUpgradeSwitchesCard switches={switches({ ...BASE, server_check_override_invalid: "enforcee" })} />);
    expect(screen.getByText("Server face check: Not running")).toBeTruthy();
    expect(screen.getByText("Server override value is invalid and is ignored")).toBeTruthy();
  });

  it("shows a switch forced by the app build as fixed", () => {
    vi.stubEnv("NEXT_PUBLIC_FACE_HD_CAMERA", "1");
    render(<FaceUpgradeSwitchesCard switches={switches(BASE)} />);
    const hd = screen.getByRole("switch", { name: "HD camera" });
    expect(hd.getAttribute("aria-checked")).toBe("true");
    expect(isDisabled(hd)).toBe(true);
    expect(screen.getByText("Fixed by the app build: always on.")).toBeTruthy();
    expect(isDisabled(screen.getByRole("switch", { name: "Auto-zoom preview" }))).toBe(false);
  });

  it("asks for a reason when the change turns a check off", () => {
    render(<FaceUpgradeSwitchesCard switches={switches(BASE)} />);
    expect(screen.queryByLabelText(/Reason for turning this check off/)).toBeNull();
    cleanup();
    render(<FaceUpgradeSwitchesCard switches={switches(BASE, true, true)} />);
    fireEvent.change(screen.getByLabelText(/Reason for turning this check off/), { target: { value: "Camera trouble" } });
    expect(setReason).toHaveBeenCalledWith("Camera trouble");
  });

  it("is read-only without settings.edit", () => {
    render(<FaceUpgradeSwitchesCard switches={switches(BASE, false)} />);
    for (const control of screen.getAllByRole("switch")) expect(isDisabled(control)).toBe(true);
    expect(screen.getByText("You can view these switches but not change them.")).toBeTruthy();
  });
});
