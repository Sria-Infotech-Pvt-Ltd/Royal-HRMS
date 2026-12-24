import { describe, expect, it } from "vitest";
import { pendingApproverName, timesheetStageLabel } from "./projects";

const p = (name: string) => ({ id: name, name, employee_id: "", branch: "", department: "" });

describe("timesheet L1 / L2 display", () => {
  it("labels a timesheet approved at L1 as L2 pending; other statuses unchanged", () => {
    expect(timesheetStageLabel({ status: "submitted", approval_level: 2 })).toBe("Approved at L1 · L2 pending");
    expect(timesheetStageLabel({ status: "submitted", approval_level: 1 })).toBe("Submitted");
    expect(timesheetStageLabel({ status: "submitted" })).toBe("Submitted");
    expect(timesheetStageLabel({ status: "approved", approval_level: 2 })).toBe("Approved");
  });

  it("names who must act now", () => {
    expect(pendingApproverName({ approver: p("Rahul"), current_approver: p("Rahul"), approval_level: 1 })).toBe("Rahul");
    expect(pendingApproverName({ approver: p("Rahul"), current_approver: p("Jane"), approval_level: 2 })).toBe("Jane");
    expect(pendingApproverName({ approver: p("Rahul"), current_approver: null, approval_level: 2 })).toBe("HR");
    expect(pendingApproverName({ approver: null })).toBe("HR");
  });
});
