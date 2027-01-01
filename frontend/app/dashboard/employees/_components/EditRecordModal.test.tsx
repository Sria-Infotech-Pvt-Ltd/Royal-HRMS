// @vitest-environment jsdom
// Edit an employee, press Save: the real screen with a fake server. It closes only after everything was stored.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }));
const showToast = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: api, isSessionKnownExpired: () => false }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }), usePathname: () => "/", useSearchParams: () => new URLSearchParams() }));

import { API } from "@/lib/api/endpoints";
import type { Employee } from "../_data";
import EditRecordModal from "./EditRecordModal";

const EMPLOYEE = { id: "9000001", code: "9000001", uuid: "u-1", firstName: "Asha", lastName: "Rao", email: "asha@example.com" } as Employee;   // what the screen reads
const RECORD = {
  uuid: "u-1", employee_id: "9000001", full_name: "Asha Rao", first_name: "Asha", middle_name: "", last_name: "Rao", email: "asha@example.com", phone: "+91 9000000001", employee_type: "Permanent",
  branch: "Hyderabad", date_of_joining: "2026-01-05", work_mode: "office", designation: "Engineer", documents: [],
  profile: { display_name: "Asha Rao", gender: "female", nationality: "Indian", date_of_birth: "1998-02-03", account_holder_name: "Asha Rao", esi_covered: true, pf_covered: true, pan_masked: "ABC••••F" },
};
const NOTHING_READ = { is_ready: true, waiting_message: "", can_read_pictures: true, has_consent: false, consent_text_version: "1", consent_history: [], readings: [] };
const refused = (status: number, message: string) => ({ message, status, data: { success: false, message, data: null }, response: { status, data: { success: false, message, data: null } } });
const onClose = vi.fn();
const onChanged = vi.fn();

beforeEach(() => {
  for (const call of [...Object.values(api), showToast, onClose, onChanged]) call.mockReset();
  api.get.mockImplementation(async (url: string) => {
    if (url === API.employees.detail("9000001")) return { data: { data: RECORD } };
    if (url === API.employees.documentReading("9000001").state) return { data: { data: NOTHING_READ } };
    if (url === API.employees.editDraft("9000001")) return { data: { data: { draft: null } } };
    if (url === API.onboarding.educationExperienceFieldConfig) return { data: { data: { education: [], experience: [] } } };
    if (url.includes("/onboarding/") || url.includes("/payroll/")) return { data: { data: [] } };
    return { data: { data: { results: [], states: [], districts: [], countries: [] } } };
  });
  api.put.mockResolvedValue({ data: { data: RECORD } });
  api.delete.mockResolvedValue({ data: {} });
});
afterEach(() => cleanup());

const open = async () => {
  render(<EditRecordModal employee={EMPLOYEE} onClose={onClose} onChanged={onChanged} />);
  return screen.findByDisplayValue("Asha Rao");
};
const pressSave = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));

describe("Edit full record: Save", () => {
  it("stores the change, says so, refreshes what is behind and closes", async () => {
    fireEvent.change(await open(), { target: { value: "Asha R" } });
    pressSave();
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.put.mock.calls).toEqual([[API.employees.detail("9000001"), { display_name: "Asha R" }]]);
    expect(showToast).toHaveBeenCalledWith("Employee details updated successfully.", "success");
    expect(onChanged).toHaveBeenCalled();
  });

  it("stays open with everything typed and the reason when it fails, and can be tried again", async () => {
    api.put.mockRejectedValueOnce(refused(400, "The display name is too long."));
    fireEvent.change(await open(), { target: { value: "Asha R" } });
    pressSave();
    expect((await screen.findAllByText("The display name is too long.")).length).toBeGreaterThan(0);
    expect(onClose).not.toHaveBeenCalled();
    expect(showToast).not.toHaveBeenCalled();
    expect(screen.getByDisplayValue("Asha R")).toBeTruthy();
    pressSave();
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(showToast).toHaveBeenCalledWith("Employee details updated successfully.", "success");
  });

  it("sends nothing when nothing was changed", async () => {
    await open();
    pressSave();
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.put).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledWith(expect.stringContaining("Nothing was changed"), "info");
  });

  it("shows the joining date and the name as fixed", async () => {
    await open();
    expect(screen.getByDisplayValue("Asha")).toHaveProperty("readOnly", true);
    expect(screen.getByDisplayValue("Rao")).toHaveProperty("readOnly", true);
    fireEvent.click(screen.getByRole("button", { name: /Employment/ }));
    expect(await screen.findByText("Fixed once the employee has joined.")).toBeTruthy();
  });

  it("shows a stored number masked, read-only, and does not send it back", async () => {
    fireEvent.change(await open(), { target: { value: "Asha R" } });
    fireEvent.click(screen.getByRole("button", { name: /Statutory/ }));
    expect(await screen.findByDisplayValue("ABC••••F")).toHaveProperty("readOnly", true);
    pressSave();
    await waitFor(() => expect(api.put).toHaveBeenCalled());
    expect(api.put.mock.calls[0][1]).toEqual({ display_name: "Asha R" });
  });

  it("says that the record could not be loaded instead of showing blanks a save would store", async () => {
    const answer = api.get.getMockImplementation();
    api.get.mockImplementation(async (url: string) => { if (url === API.employees.detail("9000001")) throw refused(500, "The server is busy."); return answer?.(url); });
    render(<EditRecordModal employee={EMPLOYEE} onClose={onClose} />);
    expect(await screen.findByText("The server is busy.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
    api.get.mockImplementation(async (url: string) => answer?.(url));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findAllByDisplayValue("Asha Rao")).not.toHaveLength(0);
  });
});
