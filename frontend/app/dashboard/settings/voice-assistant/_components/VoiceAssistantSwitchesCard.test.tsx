// @vitest-environment jsdom
// Settings -> Voice Assistant: changes are a draft until Save (Discard drops them); the seat count and warning,
// overrides, read-only view.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { VoiceSwitchesAdmin } from "@/types/featureSwitches";

const save = vi.fn();
const change = vi.fn();
const discard = vi.fn();
const push = vi.fn();
let values: VoiceSwitchesAdmin | null = null;
let canEdit = true;
let isDirty = false;
let needsReason = false;
const setReason = vi.fn();
vi.mock("@/hooks/useAdminSwitches", () => ({
  useAdminSwitches: () => ({
    saved: values, draft: values, loading: false, error: null, canEdit, isDirty, isSaving: false, change, discard, save,
    needsReason, reason: "", setReason,
  }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

import VoiceAssistantSwitchesCard from "./VoiceAssistantSwitchesCard";

const BASE: VoiceSwitchesAdmin = {
  assistant_mode: "off", streaming: false, assistant_mode_effective: "off",
  assistant_mode_overridden_by_server: false, streaming_effective: false, streaming_overridden_by_server: false,
  assistant_seats: 2,
};

beforeEach(() => {
  save.mockReset(); change.mockReset(); discard.mockReset(); push.mockReset();
  values = { ...BASE }; canEdit = true; isDirty = false; needsReason = false; setReason.mockReset();
});
afterEach(cleanup);

const isDisabled = (element: HTMLElement) => element.hasAttribute("disabled");

describe("VoiceAssistantSwitchesCard", () => {
  it("changes only the draft - nothing is saved until Save", () => {
    render(<VoiceAssistantSwitchesCard />);
    fireEvent.change(screen.getByLabelText("AI assistant"), { target: { value: "shadow" } });
    expect(change).toHaveBeenCalledWith({ assistant_mode: "shadow" });
    fireEvent.click(screen.getByRole("switch", { name: "Live speech" }));
    expect(change).toHaveBeenCalledWith({ streaming: true });
    expect(save).not.toHaveBeenCalled();
  });

  it("offers Save and Discard Changes only when there are unsaved changes", () => {
    render(<VoiceAssistantSwitchesCard />);
    expect(isDisabled(screen.getByRole("button", { name: "Save" }))).toBe(true);
    expect(isDisabled(screen.getByRole("button", { name: "Discard Changes" }))).toBe(true);
    cleanup();
    isDirty = true;
    render(<VoiceAssistantSwitchesCard />);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Discard Changes" }));
    expect(discard).toHaveBeenCalledTimes(1);
  });

  it("shows how many positions have the permission and links to Permissions", () => {
    render(<VoiceAssistantSwitchesCard />);
    expect(screen.getByText(/Positions with the permission: 2/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Manage in Permissions" }));
    expect(push).toHaveBeenCalledWith("/dashboard/settings/access");
  });

  it("warns when the assistant is on but no position has the permission", () => {
    values = { ...BASE, assistant_mode: "on", assistant_mode_effective: "on", assistant_seats: 0 };
    render(<VoiceAssistantSwitchesCard />);
    expect(screen.getByText("No position has the permission yet, so nobody gets the assistant.")).toBeTruthy();
  });

  it("shows the server value and locks the control when the server configuration decides", () => {
    values = { ...BASE, streaming_overridden_by_server: true, streaming_effective: true };
    render(<VoiceAssistantSwitchesCard />);
    const live = screen.getByRole("switch", { name: "Live speech" });
    expect(isDisabled(live)).toBe(true);
    expect(live.getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText(/VOICE_STREAMING_ENABLED/)).toBeTruthy();
  });

  it("never asks for a reason for the voice switches, but shows the field if a rule ever needs one", () => {
    isDirty = true;
    render(<VoiceAssistantSwitchesCard />);
    expect(screen.queryByLabelText(/Reason for turning this check off/)).toBeNull();
    cleanup();
    needsReason = true;
    render(<VoiceAssistantSwitchesCard />);
    fireEvent.change(screen.getByLabelText(/Reason for turning this check off/), { target: { value: "Pilot over" } });
    expect(setReason).toHaveBeenCalledWith("Pilot over");
  });

  it("is read-only without settings.edit", () => {
    canEdit = false;
    render(<VoiceAssistantSwitchesCard />);
    expect(isDisabled(screen.getByLabelText("AI assistant"))).toBe(true);
    expect(isDisabled(screen.getByRole("switch", { name: "Live speech" }))).toBe(true);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });
});
