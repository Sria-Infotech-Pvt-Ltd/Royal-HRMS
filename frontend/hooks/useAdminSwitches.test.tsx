// @vitest-environment jsdom
// useAdminSwitches: changes are a draft (nothing is sent) until save(); save sends only the changed fields in one PATCH;
// discard drops the draft; a refused save keeps the draft so the admin can retry.
import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const showToast = vi.fn();
const clientPatch = vi.fn();
let canEdit = true;
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: (code: string) => code === "settings.edit" && canEdit }));
const LOADED = { streaming: false, assistant_mode: "off" };
vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({ data: LOADED, loading: false, error: null, refetch: () => {} }),
}));
vi.mock("@/lib/clientApi", () => ({ default: { patch: (...args: unknown[]) => clientPatch(...args) } }));

import { useAdminSwitches } from "./useAdminSwitches";
import { faceSwitchesLowerProtection, lowersProtectionRuleFor } from "@/lib/adminSwitchReasonRules";
import { API } from "@/lib/api/endpoints";

interface Values { streaming: boolean; assistant_mode: string }
const URL_ADMIN = "/voice/switches/admin/";

beforeEach(() => { showToast.mockReset(); clientPatch.mockReset(); canEdit = true; });

describe("useAdminSwitches", () => {
  it("shows the loaded values and whether the person may edit them", () => {
    canEdit = false;
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    expect(result.current.draft).toEqual(LOADED);
    expect(result.current.saved).toEqual(LOADED);
    expect(result.current.canEdit).toBe(false);
    expect(result.current.isDirty).toBe(false);
  });

  it("only changes the draft until saved - nothing is sent", () => {
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    act(() => result.current.change({ streaming: true }));
    expect(result.current.draft).toEqual({ ...LOADED, streaming: true });
    expect(result.current.saved).toEqual(LOADED);
    expect(result.current.isDirty).toBe(true);
    expect(clientPatch).not.toHaveBeenCalled();
  });

  it("is not dirty when a switch is flipped back to its saved value", () => {
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    act(() => result.current.change({ streaming: true }));
    act(() => result.current.change({ streaming: false }));
    expect(result.current.isDirty).toBe(false);
  });

  it("discard drops the draft", () => {
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    act(() => result.current.change({ streaming: true, assistant_mode: "shadow" }));
    act(() => result.current.discard());
    expect(result.current.draft).toEqual(LOADED);
    expect(result.current.isDirty).toBe(false);
  });

  it("saves only the changed fields in one request and shows the server's answer", async () => {
    clientPatch.mockResolvedValue({ data: { status: "success", message: "Saved.", data: { streaming: true, assistant_mode: "off" } } });
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    act(() => result.current.change({ streaming: true, assistant_mode: "off" }));
    let isSaved = false;
    await act(async () => { isSaved = await result.current.save(); });
    expect(isSaved).toBe(true);
    expect(clientPatch).toHaveBeenCalledTimes(1);
    expect(clientPatch).toHaveBeenCalledWith(URL_ADMIN, { streaming: true });
    expect(result.current.saved).toEqual({ streaming: true, assistant_mode: "off" });
    expect(result.current.isDirty).toBe(false);
    expect(showToast).toHaveBeenCalledWith("Saved.", "success");
  });

  it("sends nothing when there is nothing to save", async () => {
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    let isSaved = false;
    await act(async () => { isSaved = await result.current.save(); });
    expect(isSaved).toBe(true);
    expect(clientPatch).not.toHaveBeenCalled();
  });

  it("needs no reason for the voice switches, even when one is turned off", () => {
    expect(lowersProtectionRuleFor(API.voice.switchesAdmin)({ streaming: true }, { streaming: false })).toBe(false);
  });

  it("asks for a reason when a change lowers a protection and sends it with the change", async () => {
    clientPatch.mockResolvedValue({ data: { message: "Saved.", data: { streaming: false, assistant_mode: "off" } } });
    const lowersProtection = (saved: object, changes: object) => "assistant_mode" in changes;
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN, { lowersProtection }));
    act(() => result.current.change({ assistant_mode: "shadow" }));
    expect(result.current.needsReason).toBe(true);
    let isSaved = true;
    await act(async () => { isSaved = await result.current.save(); });
    expect(isSaved).toBe(false);
    expect(clientPatch).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledWith("Please give a reason for turning this check off.", "error");
    act(() => result.current.setReason("  Pilot paused  "));
    await act(async () => { isSaved = await result.current.save(); });
    expect(isSaved).toBe(true);
    expect(clientPatch).toHaveBeenCalledWith(URL_ADMIN, { assistant_mode: "shadow", reason: "Pilot paused" });
    expect(result.current.reason).toBe("");
  });

  it("shows the server's message when it refuses a change without a reason", async () => {
    clientPatch.mockRejectedValue({ message: "Please give a reason for turning this check off." });
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN, { lowersProtection: () => false }));
    act(() => result.current.change({ streaming: true }));
    await act(async () => { await result.current.save(); });
    expect(showToast).toHaveBeenCalledWith("Please give a reason for turning this check off.", "error");
  });

  it("face rule: a switch on -> off or a weaker server check lowers protection; the opposite does not", () => {
    const saved = { hd_camera: true, roi_detect: false, server_check: "enforce" };
    expect(faceSwitchesLowerProtection(saved, { hd_camera: false })).toBe(true);
    expect(faceSwitchesLowerProtection(saved, { roi_detect: true })).toBe(false);
    expect(faceSwitchesLowerProtection(saved, { server_check: "record" })).toBe(true);
    expect(faceSwitchesLowerProtection({ server_check: "record" }, { server_check: "off" })).toBe(true);
    expect(faceSwitchesLowerProtection({ server_check: "off" }, { server_check: "record" })).toBe(false);
    expect(lowersProtectionRuleFor(API.attendance.faceCaptureSwitchesAdmin)).toBe(faceSwitchesLowerProtection);
  });

  it("keeps the draft and shows the server's reason when the save is refused", async () => {
    clientPatch.mockRejectedValue({ message: "Not released yet." });
    const { result } = renderHook(() => useAdminSwitches<Values>(URL_ADMIN));
    act(() => result.current.change({ streaming: true }));
    let isSaved = true;
    await act(async () => { isSaved = await result.current.save(); });
    expect(isSaved).toBe(false);
    expect(result.current.saved).toEqual(LOADED);
    expect(result.current.draft).toEqual({ ...LOADED, streaming: true });
    expect(showToast).toHaveBeenCalledWith("Not released yet.", "error");
  });
});
