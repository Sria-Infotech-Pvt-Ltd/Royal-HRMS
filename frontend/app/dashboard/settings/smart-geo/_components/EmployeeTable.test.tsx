// @vitest-environment jsdom
// The Smart Geo employee table: what each person shows, the ticks, and which actions each row offers.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SmartGeoEmployee } from "@/types/smartGeo";
import EmployeeTable from "./EmployeeTable";

afterEach(cleanup);

const OFF_PERSON: SmartGeoEmployee = { employeeId: "e1", branchId: 1, branchName: "Kondapur", employeeCode: "EMP001", name: "Asha Rao", isEnabled: false, mode: null, monitoringBranchId: null, deviceState: "none", codeRequestedAt: null, codePending: false, codeEmail: { status: "not_emailed", at: null } };
const ON_PERSON: SmartGeoEmployee = { employeeId: "e2", branchId: 1, branchName: "Kondapur", employeeCode: "EMP002", name: "Ravi Kumar", isEnabled: true, mode: "shadow", monitoringBranchId: 1, deviceState: "active", codeRequestedAt: null, codePending: false, codeEmail: { status: "not_emailed", at: null } };
const SIGNED_OUT: SmartGeoEmployee = { employeeId: "e3", branchId: 1, branchName: "Kondapur", employeeCode: "EMP003", name: "Meena Das", isEnabled: true, mode: "shadow", monitoringBranchId: 1, deviceState: "suspended", codeRequestedAt: null, codePending: false, codeEmail: { status: "not_emailed", at: null } };

it("shows each person's code email state and a waiting code", () => {
  const sent: SmartGeoEmployee = { ...OFF_PERSON, employeeId: "e9", branchId: 1, branchName: "Kondapur", employeeCode: "EMP009", name: "Kiran Rao", isEnabled: true, codePending: true, codeEmail: { status: "sent", at: "2026-12-22T08:00:00Z" } };
  const failed: SmartGeoEmployee = { ...OFF_PERSON, employeeId: "e8", branchId: 1, branchName: "Kondapur", employeeCode: "EMP008", name: "Lata Rao", isEnabled: true, codeEmail: { status: "failed", at: "2026-12-22T08:00:00Z" } };
  render(<EmployeeTable rows={[sent, failed, ON_PERSON]} isLoading={false} selected={new Set()} canChange onToggle={vi.fn()} onToggleAll={vi.fn()} onAction={vi.fn()} />);
  expect(screen.getByText(/^Emailed/)).toBeTruthy();
  expect(screen.getByText(/^Email failed/)).toBeTruthy();
  expect(screen.getByText("Code waiting")).toBeTruthy();
});

function renderTable(overrides: Partial<React.ComponentProps<typeof EmployeeTable>> = {}) {
  const props = {
    rows: [OFF_PERSON, ON_PERSON, SIGNED_OUT], isLoading: false, selected: new Set<string>(), canChange: true,
    onToggle: vi.fn(), onToggleAll: vi.fn(), onAction: vi.fn(), ...overrides,
  };
  render(<EmployeeTable {...props} />);
  return props;
}

describe("EmployeeTable", () => {
  it("shows each person's name, code, Smart Geo state and phone state in plain words", () => {
    renderTable();
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText("EMP002")).toBeTruthy();
    expect(screen.getByText("No phone yet")).toBeTruthy();
    expect(screen.getByText("Phone ready")).toBeTruthy();
    expect(screen.getByText("Signed out")).toBeTruthy();
    expect(screen.getAllByText("On")).toHaveLength(2);
    expect(screen.getAllByText("Off")).toHaveLength(1);
  });

  it("offers Turn on to a person who is off, and Turn off plus Phone code to one who is on", () => {
    const props = renderTable();
    fireEvent.click(screen.getAllByRole("button", { name: "Turn on" })[0]);
    expect(props.onAction).toHaveBeenCalledWith("turnOn", OFF_PERSON);
    fireEvent.click(screen.getAllByRole("button", { name: "Turn off" })[0]);
    expect(props.onAction).toHaveBeenCalledWith("turnOff", ON_PERSON);
    fireEvent.click(screen.getAllByRole("button", { name: "Phone code" })[0]);
    expect(props.onAction).toHaveBeenCalledWith("phoneCode", ON_PERSON);
  });

  it("offers Remove phone only when there is a phone to remove", () => {
    renderTable();
    expect(screen.getAllByRole("button", { name: "Remove phone" })).toHaveLength(2);   // the active and the signed-out phone, not "No phone yet"
  });

  it("flags only the person who asked HR for a new phone code", () => {
    renderTable({ rows: [OFF_PERSON, { ...ON_PERSON, codeRequestedAt: "2026-12-19T10:00:00Z" }] });
    expect(screen.getAllByText("Asked for a new phone code")).toHaveLength(1);
  });

  it("shows the employee's reason as plain text next to the request flag", () => {
    const reason = "<b>Lost</b> my phone";
    renderTable({ rows: [{ ...ON_PERSON, codeRequestedAt: "2026-12-19T10:00:00Z", codeRequestReason: reason }] });
    expect(screen.getByText(`Employee's reason: ${reason}`)).toBeTruthy();
    expect(document.querySelector(".code-request-reason b")).toBeNull();
  });

  it("ticks one person or everyone on the page", () => {
    const props = renderTable();
    fireEvent.click(screen.getByLabelText("Select Asha Rao"));
    expect(props.onToggle).toHaveBeenCalledWith("e1");
    fireEvent.click(screen.getByLabelText("Select everyone on this page"));
    expect(props.onToggleAll).toHaveBeenCalledWith(true);
  });

  it("shows an empty message and a loading message", () => {
    renderTable({ rows: [] });
    expect(screen.getByText("No employees found in this branch.")).toBeTruthy();
    cleanup();
    renderTable({ rows: [], isLoading: true });
    expect(screen.getByText("Loading…")).toBeTruthy();
  });

  it("shows no actions and no ticks to someone who may only look", () => {
    renderTable({ canChange: false });
    expect(screen.queryByRole("button", { name: "Turn on" })).toBeNull();
    expect(screen.getByLabelText("Select Asha Rao").hasAttribute("disabled")).toBe(true);
  });
});
