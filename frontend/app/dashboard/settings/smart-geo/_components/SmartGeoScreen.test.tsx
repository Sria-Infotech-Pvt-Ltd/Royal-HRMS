// @vitest-environment jsdom
// Settings -> Smart Geo: picking a branch, turning people on or off with a written reason, the phone code shown once, and the no-access notice.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SmartGeoBranch, SmartGeoBulkResult, SmartGeoEmployeePage } from "@/types/smartGeo";

const branchHook = { branches: [] as SmartGeoBranch[], loading: false, error: null as string | null, status: null as number | null, refetch: vi.fn() };
const employeeHook = { page: null as SmartGeoEmployeePage | null, loading: false, error: null as string | null, refetch: vi.fn() };
const actions = { isBusy: false, setBranchEmployees: vi.fn(), openEnrollment: vi.fn(), revokeDevice: vi.fn() };
vi.mock("@/hooks/useSmartGeoBranches", () => ({ useSmartGeoBranches: () => branchHook }));
vi.mock("@/hooks/useSmartGeoEmployees", () => ({ useSmartGeoEmployees: () => employeeHook }));
vi.mock("@/hooks/useSmartGeoSummary", () => ({ useSmartGeoSummary: () => ({ summary: { branchId: null, people: 2, switchedOn: 1, switchedOff: 1, phone: { registered: 1, suspended: 0, codeWaiting: 0, noPhone: 0 }, codeEmail: { emailed: 0, failed: 0, noAddress: 0, notEmailed: 0 } }, loading: false, error: null, refetch: vi.fn() }) }));
vi.mock("@/hooks/useSmartGeoActions", () => ({ useSmartGeoActions: () => actions }));
vi.mock("@/hooks/useSmartGeoSettings", () => ({ useSmartGeoSettings: () => ({ settings: { isEnabled: true }, loading: false, error: null, status: null, isSaving: false, setEnabled: vi.fn() }) }));

import SmartGeoScreen from "./SmartGeoScreen";

const KONDAPUR: SmartGeoBranch = { branchId: 1, name: "Kondapur", isActive: true, hasGeofence: true, employeeCount: 2, enabledCount: 0 };
const PAGE: SmartGeoEmployeePage = {
  count: 2, page: 1, page_size: 100, total_pages: 1,
  results: [
    { employeeId: "e1", branchId: 1, branchName: "Kondapur", employeeCode: "EMP001", name: "Asha Rao", isEnabled: false, mode: null, monitoringBranchId: null, deviceState: "none", codeRequestedAt: null, codePending: false, codeEmail: { status: "not_emailed", at: null } },
    { employeeId: "e2", branchId: 1, branchName: "Kondapur", employeeCode: "EMP002", name: "Ravi Kumar", isEnabled: true, mode: "shadow", monitoringBranchId: 1, deviceState: "active", codeRequestedAt: null, codePending: false, codeEmail: { status: "not_emailed", at: null } },
  ],
};

beforeEach(() => {
  Object.assign(branchHook, { branches: [KONDAPUR], loading: false, error: null, status: null });
  Object.assign(employeeHook, { page: PAGE, loading: false, error: null });
  actions.setBranchEmployees.mockReset(); actions.openEnrollment.mockReset(); actions.revokeDevice.mockReset();
  branchHook.refetch.mockReset(); employeeHook.refetch.mockReset();
});
afterEach(cleanup);

function chooseKondapur() {
  render(<SmartGeoScreen />);
  fireEvent.change(screen.getByLabelText("Branch"), { target: { value: "1" } });
}
function typeReason(text: string) {
  fireEvent.change(screen.getByLabelText("Reason (kept in the audit log)"), { target: { value: text } });
}

describe("SmartGeoScreen", () => {
  it("shows everyone in every branch until one branch is chosen, then that branch with how many are on", () => {
    render(<SmartGeoScreen />);
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText(/Choose a branch to tick several people/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Branch"), { target: { value: "1" } });
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText("0 of 2 people are switched on.")).toBeTruthy();
  });

  it("shows a plain notice instead of the screen when the server refuses access", () => {
    branchHook.status = 403;
    render(<SmartGeoScreen />);
    expect(screen.getByRole("alert").textContent).toContain("You do not have access to Smart Geo");
    expect(screen.queryByLabelText("Branch")).toBeNull();
  });

  it("warns that a branch with no office location cannot be switched on and blocks turning on", () => {
    branchHook.branches = [{ ...KONDAPUR, hasGeofence: false }];
    chooseKondapur();
    expect(screen.getByText(/no office location set up/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Select Asha Rao"));
    expect((screen.getByRole("button", { name: "Turn on for selected" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("turns the ticked people on only after a written reason of at least three characters", async () => {
    actions.setBranchEmployees.mockResolvedValue({ branchId: 1, isEnabled: true, updated: 1, unchanged: 0, failed: 0, results: [{ employeeId: "e1", outcome: "updated", code: "" }] } satisfies SmartGeoBulkResult);
    chooseKondapur();
    fireEvent.click(screen.getByLabelText("Select Asha Rao"));
    expect(screen.getByText("1 selected")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Turn on for selected" }));
    const confirm = () => screen.getAllByRole("button", { name: "Turn on" }).at(-1) as HTMLButtonElement;   // the window's own button comes after the row buttons
    expect(confirm().disabled).toBe(true);
    typeReason("ab");
    expect(confirm().disabled).toBe(true);
    typeReason("Pilot for Kondapur");
    expect(confirm().disabled).toBe(false);
    fireEvent.click(confirm());
    await waitFor(() => expect(actions.setBranchEmployees).toHaveBeenCalledWith(1, ["e1"], true, "Pilot for Kondapur", false));
    expect(await screen.findByText("1 changed, 0 already as asked, 0 could not be changed.")).toBeTruthy();
  });

  it("names each person who could not be switched, with the reason in plain words", async () => {
    actions.setBranchEmployees.mockResolvedValue({
      branchId: 1, isEnabled: true, updated: 0, unchanged: 0, failed: 1, results: [{ employeeId: "e1", outcome: "failed", code: "BRANCH_GEOFENCE_NOT_CONFIGURED" }],
    } satisfies SmartGeoBulkResult);
    chooseKondapur();
    fireEvent.click(screen.getAllByRole("button", { name: "Turn on" })[0]);
    typeReason("Pilot");
    fireEvent.click(screen.getAllByRole("button", { name: "Turn on" }).at(-1) as HTMLElement);   // the confirm button in the window is the last one
    expect(await screen.findByText(/Asha Rao: The branch has no office location set up/)).toBeTruthy();
  });

  it("shows the phone code once and forgets it when the window closes", async () => {
    actions.openEnrollment.mockResolvedValue({ enrollmentCode: "AB12-CD34", enrollmentExpiresAt: "2026-12-17T12:00:00Z" });
    chooseKondapur();
    fireEvent.click(screen.getByRole("button", { name: "Phone code" }));
    typeReason("New phone");
    fireEvent.click(screen.getByRole("button", { name: "Create code" }));
    await waitFor(() => expect(actions.openEnrollment).toHaveBeenCalledWith("e2", "New phone"));
    expect(await screen.findByText("AB12-CD34")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText("AB12-CD34")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Phone code" }));
    expect(screen.queryByText("AB12-CD34")).toBeNull();
  });

  it("removes a phone after a reason and closes the window when it worked", async () => {
    actions.revokeDevice.mockResolvedValue(true);
    chooseKondapur();
    fireEvent.click(screen.getByRole("button", { name: "Remove phone" }));
    typeReason("Phone lost");
    fireEvent.click(screen.getAllByRole("button", { name: "Remove phone" }).at(-1) as HTMLElement);
    await waitFor(() => expect(actions.revokeDevice).toHaveBeenCalledWith("e2", "Phone lost"));
    await waitFor(() => expect(screen.queryByLabelText("Reason (kept in the audit log)")).toBeNull());
  });
});

describe("SmartGeoScreen: turn on and email codes", () => {
  it("turns the ticked people on, asks the server to email their codes, and reports who still needs a code from HR", async () => {
    actions.setBranchEmployees.mockResolvedValue({
      branchId: 1, isEnabled: true, updated: 1, unchanged: 0, failed: 0, codesEmailed: 0, codesSkipped: 0, codesNeedYou: 1,
      results: [{ employeeId: "e1", outcome: "updated", code: "", codeStatus: "email_failed" }],
    } satisfies SmartGeoBulkResult);
    chooseKondapur();
    fireEvent.click(screen.getByLabelText("Select Asha Rao"));
    fireEvent.click(screen.getByRole("button", { name: "Turn on and email codes" }));
    expect(screen.getByText(/Anyone without a phone gets a one-time phone code by email/)).toBeTruthy();
    typeReason("Pilot for Kondapur");
    fireEvent.click(screen.getAllByRole("button", { name: "Turn on and email codes" }).at(-1) as HTMLElement);   // the window's own button comes last
    await waitFor(() => expect(actions.setBranchEmployees).toHaveBeenCalledWith(1, ["e1"], true, "Pilot for Kondapur", true));
    expect(await screen.findByText("0 codes emailed, 0 already had a phone or a code, 1 need a code from you.")).toBeTruthy();
    expect(screen.getByText(/Asha Rao: The email could not be sent. Use Phone code on their row./)).toBeTruthy();
  });

  it("is blocked for a branch with no office location, like the plain turn-on", () => {
    branchHook.branches = [{ ...KONDAPUR, hasGeofence: false }];
    chooseKondapur();
    fireEvent.click(screen.getByLabelText("Select Asha Rao"));
    expect((screen.getByRole("button", { name: "Turn on and email codes" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
