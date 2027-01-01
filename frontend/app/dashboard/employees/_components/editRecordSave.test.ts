// The order of saving, and what is kept when something is refused. Only the network is replaced.
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ put: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api }));

import { API } from "@/lib/api/endpoints";
import { formFromEmployee, type EditRecordForm, type EditableEmployee } from "./editRecordForm";
import { EDIT_STEP, NO_STEP, saveEditedRecord, type SaveRequest } from "./editRecordSave";

const RECORD = { uuid: "u-1", first_name: "Asha", last_name: "Rao", full_name: "Asha Rao", employee_type: "Permanent", profile: { gender: "female" } } as unknown as EditableEmployee;   // only what the form reads
const degree = (id: string, institution: string) => ({ id, institution }) as EditRecordForm["educationEntries"][number];   // the other columns are optional here
const asset = (id: string, tag_number = "") => ({ id, asset_type: "laptop", tag_number, condition: "new" }) as EditRecordForm["assetEntries"][number];

const before = (): EditRecordForm => ({ ...formFromEmployee(RECORD), educationEntries: [degree("e-1", "JNTU"), degree("e-2", "OU")] });
const saveFamily = vi.fn();
const run = (now: EditRecordForm, over: Partial<SaveRequest> = {}) =>
  saveEditedRecord({ before: before(), now, employeeCode: "9000001", employeeUuid: "u-1", contactChanges: {}, saveFamily, ...over });
const refusal = (status: number, message: string, errors: Record<string, string[]> = {}) => ({ message, status, data: { success: false, message, data: errors }, response: { status, data: { success: false, message, data: errors } } });

beforeEach(() => {
  Object.values(api).forEach(call => call.mockReset().mockResolvedValue({ data: {} }));
  saveFamily.mockReset().mockImplementation(async (family, nominees) => ({ saved: { family, nominees }, problem: null }));
});

describe("saving an edited record", () => {
  it("sends only the changed field of the employee record and leaves every other section alone", async () => {
    const now = before();
    const result = await run({ ...now, personal: { ...now.personal, displayName: "Asha R" } });
    expect(result.isSaved).toBe(true);
    expect(api.put.mock.calls).toEqual([[API.employees.detail("9000001"), { display_name: "Asha R" }]]);
    expect(api.post).not.toHaveBeenCalled();
    expect(saveFamily).not.toHaveBeenCalled();
  });

  it("adds a confirmed e-mail change to the same request", async () => {
    await run(before(), { contactChanges: { email: "asha.new@example.com" } });
    expect(api.put).toHaveBeenCalledWith(API.employees.detail("9000001"), { email: "asha.new@example.com" });
  });

  it("removes, adds and changes rows of a list, and does not touch an unchanged one", async () => {
    api.post.mockResolvedValue({ data: { data: degree("e-9", "BITS") } });
    const result = await run({ ...before(), educationEntries: [degree("e-1", "JNTU"), degree("temp-1", "BITS")] });
    expect(api.delete.mock.calls).toEqual([[API.onboarding.employees.educationDetail("u-1", "e-2")]]);
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.patch).not.toHaveBeenCalled();
    expect(result.now.educationEntries.map(entry => entry.id)).toEqual(["e-1", "e-9"]);
  });

  it("creates a pay revision only when the pay was changed", async () => {
    const now = before();
    await run({ ...now, personal: { ...now.personal, bloodGroup: "O+" } });
    expect(api.post).not.toHaveBeenCalled();
    await run({ ...now, employment: { ...now.employment, annual_ctc: "600000" } });
    expect(api.post).toHaveBeenCalledWith(API.payroll.employeeSalary, expect.objectContaining({ employee: "u-1", annual_ctc: "600000" }));
  });
});

describe("when the server or a rule refuses", () => {
  it("says why and on which step, and keeps everything typed", async () => {
    api.put.mockRejectedValue(refusal(400, "Enter a valid PAN.", { pan_number: ["Enter a valid PAN."] }));
    const now = before();
    const typed = { ...now, statutory: { ...now.statutory, pan_number: "ABC" } };
    const result = await run(typed);
    expect(result).toMatchObject({ isSaved: false, step: EDIT_STEP.statutory, message: "Enter a valid PAN.", fieldErrors: { pan_number: "Enter a valid PAN." } });
    expect(result.now).toEqual(typed);
  });

  it("stays on the open step when the reason is not about a field", async () => {
    api.put.mockRejectedValue(refusal(500, "Something went wrong."));
    const now = before();
    expect(await run({ ...now, personal: { ...now.personal, displayName: "A" } })).toMatchObject({ isSaved: false, step: NO_STEP });
  });

  it("stops at nominee shares that are not 100% and sends nothing else", async () => {
    saveFamily.mockResolvedValue({ saved: null, problem: "They must add up to exactly 100%." });
    const now = before();
    const result = await run({ ...now, personal: { ...now.personal, displayName: "A" }, nomineeEntries: [{ id: "n", family_member: "f", scheme: "epf_eps", share_percentage: "70" }] });
    expect(result).toMatchObject({ isSaved: false, step: EDIT_STEP.family, message: "They must add up to exactly 100%." });
    expect(api.put).not.toHaveBeenCalled();
  });

  it("does not store a section twice when Save is pressed again after a refusal", async () => {
    api.post.mockResolvedValue({ data: { data: asset("a-1", "LAP-7") } });
    api.put.mockRejectedValueOnce(refusal(400, "Enter a valid PAN.", { pan_number: ["Enter a valid PAN."] }));
    const now = before();
    const first = await run({ ...now, assetEntries: [asset("temp-1", "LAP-7")], statutory: { ...now.statutory, pan_number: "ABC" } });
    expect(first.isSaved).toBe(false);
    expect(api.post).toHaveBeenCalledTimes(1);
    const corrected = { ...first.now, statutory: { ...first.now.statutory, pan_number: "ABCDE1234F" } };
    const second = await run(corrected, { before: first.before });
    expect(second.isSaved).toBe(true);
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.put).toHaveBeenLastCalledWith(API.employees.detail("9000001"), { pan_number: "ABCDE1234F" });
  });

  it("checks what it can before sending anything", async () => {
    const now = before();
    expect(await run({ ...now, statutory: { ...now.statutory, uan_number: "123" } })).toMatchObject({ isSaved: false, step: EDIT_STEP.statutory });
    expect(await run({ ...now, assetEntries: [{ ...asset("temp-1"), asset_type: "" }] })).toMatchObject({ isSaved: false, step: EDIT_STEP.assets });
    expect(api.put).not.toHaveBeenCalled();
    expect(api.post).not.toHaveBeenCalled();
  });
});
