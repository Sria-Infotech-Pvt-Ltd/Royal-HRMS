// What "Perform an action" checks and sends for the protected employment details. Only the network is replaced.
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ put: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api }));

import type { PerformActionValues } from "@/hooks/usePerformActionForm";
import { API } from "@/lib/api/endpoints";
import { submitPerformAction, validatePerformAction } from "@/lib/performAction";

const values = (patch: Partial<PerformActionValues>): PerformActionValues => ({
  actionType: "employment_type", reason: "contract_change", effectiveFrom: "2026-12-31", annualCtc: "", dottedLineManagerId: "", workLocation: "", branch: "",
  employmentType: "Consultant", reasonNote: "", separationType: "", lastWorkingDay: "", separationConfirmed: false, ...patch,
});
const send = (patch: Partial<PerformActionValues>, raisesRequest = false) =>
  submitPerformAction({ employeeCode: "9000001", employeeUuid: "u-1", values: values(patch), raisesRequest });
const check = (patch: Partial<PerformActionValues>) => validatePerformAction(values(patch), "Confirmed", text => text);

beforeEach(() => {
  api.put.mockReset().mockResolvedValue({ data: {} });
  api.post.mockReset().mockResolvedValue({ data: { message: "Change applied.", data: { is_applied: true } } });
});

describe("the employment type", () => {
  it("is sent with its reason and effective date, and never with the employee record", async () => {
    expect(await send({})).toBe("");
    expect(api.post).toHaveBeenCalledWith(API.employees.employmentChanges("9000001"), {
      change: "employment_type", employee_type: "Consultant", reason: "contract_change", reason_note: "", effective_date: "2026-12-31",
    });
    expect(api.put).not.toHaveBeenCalled();
  });

  it("answers with the server's message when it waits for its date", async () => {
    api.post.mockResolvedValue({ data: { message: "Scheduled. The change takes effect on 31 Jan 2027.", data: { is_applied: false } } });
    expect(await send({ effectiveFrom: "2027-01-31" })).toBe("Scheduled. The change takes effect on 31 Jan 2027.");
  });

  it("needs a type, a reason, and words for the reason Other", () => {
    expect(check({ employmentType: "" })).toBe("Select the new employment type.");
    expect(check({ reason: "" })).toBe("Select a reason.");
    expect(check({ reason: "other" })).toBe("Enter the reason for this change.");
    expect(check({})).toBe("");
  });
});

describe("an org assignment", () => {
  const move = { actionType: "org_assignment", reason: "location_transfer", employmentType: "" } as const;

  it("sends the Company Code as an employment change", async () => {
    await send({ ...move, branch: "Pune" });
    expect(api.put).not.toHaveBeenCalled();
    expect(api.post.mock.calls[0][1]).toMatchObject({ change: "org_assignment", branch: "Pune", work_location: "" });
  });

  it("sends only the dotted-line manager to the employee record, before the other change", async () => {
    await send({ ...move, dottedLineManagerId: "m-1", workLocation: "Plot 9" });
    expect(api.put).toHaveBeenCalledWith(API.employees.detail("9000001"), { dotted_line_manager_id: "m-1", effective_date: "2026-12-31", reason: "location_transfer" });
    expect(api.put.mock.invocationCallOrder[0]).toBeLessThan(api.post.mock.invocationCallOrder[0]);
    expect(check({ ...move })).toBe("Choose a dotted-line manager, a Company Code or a work location.");
  });

  it("of a manager stays a request for approval", async () => {
    await send({ ...move, workLocation: "Plot 9" }, true);
    expect(api.post).toHaveBeenCalledWith(API.employees.actionRequests("9000001"), expect.objectContaining({ action_type: "org_assignment", work_location: "Plot 9" }));
  });
});
