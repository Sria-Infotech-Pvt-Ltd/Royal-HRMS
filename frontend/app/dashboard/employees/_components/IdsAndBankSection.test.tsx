// @vitest-environment jsdom
// The "Government IDs & Bank" card: HR edits somebody's record, an employee edits their own.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";
import type { IdsAndBankRecord } from "@/types/idsAndBank";

const api = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), patch: vi.fn(), post: vi.fn() }));
const showToast = vi.hoisted(() => vi.fn());
let permissions: string[];

vi.mock("@/lib/clientApi", () => ({ default: api }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: (name: string) => permissions.includes(name) }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => ({ userId: "me" }) }));
vi.mock("@/hooks/useIfscLookup", () => ({ useIfscLookup: () => ({ lookup: async () => ({ bank: "Found Bank", branch: "Found Branch", address: "", city: "", state: "" }) }) }));

import IdsAndBankSection from "./IdsAndBankSection";

const RECORD: IdsAndBankRecord = {
  pan_masked: "••••234F", aadhaar_masked: "XXXX XXXX 9012", esi_number: "1234567890", account_number_masked: "••••9012", ifsc_code_masked: "••••1234",
  account_type: "savings", bank_name: "Sample Bank", bank_branch_name: "Main", bank_change_status: "none",
};

function show({ record = RECORD, isSelf = false, uuid = "somebody" }: { record?: IdsAndBankRecord; isSelf?: boolean; uuid?: string } = {}) {
  const onSaved = vi.fn();
  render(<IdsAndBankSection employeeCode="9000001" employeeUuid={uuid} record={record} isSelf={isSelf} revealed={null} revealError={null} onSaved={onSaved} />);
  return onSaved;
}
const edit = () => fireEvent.click(screen.getByRole("button", { name: /Edit/ }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));

beforeEach(() => {
  permissions = ["employees.view_sensitive", "employees.edit"];
  Object.values(api).forEach(call => call.mockReset());
  showToast.mockReset();
});
afterEach(() => cleanup());

describe("HR edits an employee's IDs and bank details", () => {
  it("sends only what changed, with the reason, and never the hidden numbers", async () => {
    api.put.mockResolvedValue({ data: {} });
    const onSaved = show();
    edit();
    expect((screen.getByLabelText("PAN") as HTMLInputElement).value).toBe("");
    expect(screen.getByText("Leave empty to keep ••••234F")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save" }).hasAttribute("disabled")).toBe(true);
    type("PAN", "pqrsx9876z");
    type("Reason for change", "Typing error");
    save();
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(api.put).toHaveBeenCalledWith(API.employees.detail("9000001"), { pan_number: "PQRSX9876Z", correction_reasons: { pan_number: "Typing error" } });
    expect(showToast).toHaveBeenCalledWith("Employee details updated successfully.", "success");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("wants the account number twice and fills the bank from the IFSC code", async () => {
    show();
    edit();
    type("Bank account", "998877665544");
    type("Confirm account number", "998877665545");
    type("IFSC", "HDFC0004321");
    await waitFor(() => expect((screen.getByLabelText("Bank name") as HTMLInputElement).value).toBe("Found Bank"));
    save();
    expect(screen.getByText("The two account numbers are not the same.")).toBeTruthy();
    expect(api.put).not.toHaveBeenCalled();
  });

  it("shows the server's message under the field and keeps what was typed", async () => {
    api.put.mockRejectedValue({ response: { status: 400, data: { message: "Not accepted", data: { esi_number: ["Already used."] } } } });
    show();
    edit();
    type("ESI number", "9999999999");
    save();
    await waitFor(() => expect(screen.getByText("Already used.")).toBeTruthy());
    expect((screen.getByLabelText("ESI number") as HTMLInputElement).value).toBe("9999999999");
  });

  it("forgets everything typed on Cancel", () => {
    show();
    edit();
    type("PAN", "PQRSX9876Z");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    edit();
    expect((screen.getByLabelText("PAN") as HTMLInputElement).value).toBe("");
  });

  it("offers no Edit without the right to edit, and shows nothing without the right to see", () => {
    permissions = ["employees.view_sensitive"];
    show();
    expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
    cleanup();
    permissions = ["employees.edit"];
    show();
    expect(screen.getAllByText("Permission required")).toHaveLength(3);
    expect(screen.queryByText("••••234F")).toBeNull();
    expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
  });

  it("shows the bank details waiting for a decision and records it", async () => {
    api.post.mockResolvedValue({ data: {} });
    const pending = { requested_at: "2027-01-01T10:00:00+00:00", account_number_masked: "••••5544", ifsc_code_masked: "••••4321", bank_name: "New Bank", bank_branch_name: "", account_holder_name: "", account_type: "current" };
    const onSaved = show({ record: { ...RECORD, bank_change_status: "pending", pending_bank: pending } });
    expect(screen.getByText("••••5544")).toBeTruthy();
    expect(screen.getByText("New Bank")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(api.post).toHaveBeenCalledWith(API.employees.bankChangeReview("9000001", "approve"), { requested_at: "2027-01-01T10:00:00+00:00" });
  });

  it("locks the bank details, not the IDs, while the employee's own change is undecided", () => {
    show({ record: { ...RECORD, bank_change_status: "pending", pending_bank: null } });
    edit();
    for (const label of ["Bank account", "IFSC", "Bank name", "Account type"]) expect(screen.getByLabelText(label).hasAttribute("disabled")).toBe(true);
    expect(screen.getByLabelText("PAN").hasAttribute("disabled")).toBe(false);
  });
});

describe("an employee edits their own", () => {
  beforeEach(() => { permissions = []; });

  it("saves a number already on record at once, without any permission", async () => {
    api.patch.mockResolvedValue({ data: { data: { saved: ["pan_number"] } } });
    const onSaved = show({ isSelf: true, uuid: "me" });
    edit();
    type("PAN", "PQRSX9876Z");
    expect(screen.queryByLabelText("Reason for change")).toBeNull();
    save();
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(api.patch).toHaveBeenCalledWith(API.employees.myIdsBank, { pan_number: "PQRSX9876Z" });
    expect(api.put).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledWith("Employee details updated successfully.", "success");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("keeps the form open when the server refuses", async () => {
    api.patch.mockRejectedValue({ response: { status: 400, data: { message: "Not accepted", data: { pan_number: "Please contact HR." } } } });
    const onSaved = show({ isSelf: true, uuid: "me" });
    edit();
    type("PAN", "PQRSX9876Z");
    save();
    await waitFor(() => expect(screen.getByText("Please contact HR.")).toBeTruthy());
    expect(onSaved).not.toHaveBeenCalled();
    expect((screen.getByLabelText("PAN") as HTMLInputElement).value).toBe("PQRSX9876Z");
  });

  it("names an older bank request that HR has not decided, and still lets them edit", () => {
    show({ isSelf: true, uuid: "me", record: { ...RECORD, bank_change_status: "pending", pending_bank: null } });
    expect(screen.getByText("Waiting for HR approval: Bank details")).toBeTruthy();
    edit();
    for (const label of ["PAN", "Bank account", "IFSC", "Bank name", "Account type"]) expect(screen.getByLabelText(label).hasAttribute("disabled")).toBe(false);
  });

  it("treats the record of the signed-in person in the directory the same way, without a decision about it", async () => {
    api.patch.mockResolvedValue({ data: {} });
    show({ uuid: "me", record: { ...RECORD, bank_change_status: "pending", pending_bank: null } });
    expect(screen.queryByText("Permission required")).toBeNull();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    edit();
    type("UAN", "100200300400");
    save();
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(API.employees.myIdsBank, { uan_number: "100200300400" }));
  });
});
