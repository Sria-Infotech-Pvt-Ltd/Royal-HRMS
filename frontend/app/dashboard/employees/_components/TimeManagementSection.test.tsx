// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const put = vi.hoisted(() => vi.fn());
const refetch = vi.hoisted(() => vi.fn());
const held = vi.hoisted(() => ({ setting: null as unknown }));
vi.mock("@/lib/clientApi", () => ({ default: { put } }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: held.setting, refetch }) }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));

import { API } from "@/lib/api/endpoints";
import TimeManagementSection, { type TimeExclusionSetting } from "./TimeManagementSection";

const setting = (over: Partial<TimeExclusionSetting> = {}): TimeExclusionSetting => ({
  is_excluded: false, since: null, reason: "", changed_by: "", can_change: true, is_ready: true, waiting_message: "", ...over,
});
const onChanged = vi.fn();
const mount = (value: TimeExclusionSetting | null) => { held.setting = value; render(<TimeManagementSection employeeCode="9000001" onChanged={onChanged} />); };
const press = (name: string) => fireEvent.click(screen.getAllByRole("button", { name }).at(-1)!);

beforeEach(() => { for (const call of [put, refetch, onChanged]) call.mockReset(); });
afterEach(cleanup);

describe("Time Management in the employee panel", () => {
  it("shows nothing to somebody the server refuses", () => {
    mount(null);
    expect(screen.queryByText("TIME MANAGEMENT")).toBeNull();
  });

  it("shows the state but no switch to somebody who may not change it", () => {
    mount(setting({ can_change: false }));
    expect(screen.getByText("Included")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("needs a reason, then excludes the employee and reads the setting again", async () => {
    put.mockResolvedValue({ data: {} });
    mount(setting());
    press("Exclude");
    press("Exclude");
    expect(screen.getByText("Enter the reason for this change.")).toBeTruthy();
    expect(put).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Works on client time" } });
    press("Exclude");
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(put).toHaveBeenCalledWith(API.employees.timeExclusion("9000001"), { is_excluded: true, reason: "Works on client time" });
    expect(refetch).toHaveBeenCalled();
  });

  it("says since when, why and by whom, and includes the employee again", async () => {
    put.mockResolvedValue({ data: {} });
    mount(setting({ is_excluded: true, since: "2026-12-31", reason: "Client time", changed_by: "Asha Rao" }));
    for (const text of ["Excluded", "31-12-2026", "Client time", "Asha Rao"]) expect(screen.getByText(text)).toBeTruthy();
    press("Include again");
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Back in the office" } });
    press("Include again");
    await waitFor(() => expect(put).toHaveBeenCalledWith(API.employees.timeExclusion("9000001"), { is_excluded: false, reason: "Back in the office" }));
  });

  it("keeps the dialog open with the server's answer when the change is refused", async () => {
    put.mockRejectedValue({ response: { data: { message: "This employee has left.", data: { reason: "This employee has left." } } } });
    mount(setting());
    press("Exclude");
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Works on client time" } });
    press("Exclude");
    expect(await screen.findByText("This employee has left.")).toBeTruthy();
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("says what it waits for while the database is not updated", () => {
    mount(setting({ is_ready: false, can_change: false, waiting_message: "Waiting for the update." }));
    expect(screen.getByText("Waiting for the update.")).toBeTruthy();
  });
});
