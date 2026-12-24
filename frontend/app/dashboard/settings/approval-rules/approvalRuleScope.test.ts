import { describe, expect, it } from "vitest";
import { approverQuery, canReset, rulesUrl, ruleSaveBody, sourceLabel } from "./approvalRuleScope";

describe("approval rule scope helpers", () => {
  it("lists the company default or one branch", () => {
    expect(rulesUrl("/settings/approval-rules/", null)).toBe("/settings/approval-rules/");
    expect(rulesUrl("/settings/approval-rules/", 7)).toBe("/settings/approval-rules/?branch=7");
  });

  it("loads employees only once a role is chosen, scoped to the branch", () => {
    expect(approverQuery(null, 7)).toBeNull();
    expect(approverQuery(3, null)).toBe("role=3");
    expect(approverQuery(3, 7)).toBe("role=3&branch=7");
  });

  it("labels inherited rows as the company default", () => {
    expect(sourceLabel({ inherited: true })).toBe("Company default");
    expect(sourceLabel({ inherited: false })).toBe("Branch rule");
  });

  it("shows an unconfigured Timesheet as the reporting manager and allows removing only that default", () => {
    expect(sourceLabel({ inherited: true, configured: false })).toBe("Reporting manager");
    expect(canReset({ workflow_type: "timesheet", inherited: false, configured: true }, null)).toBe(true);
    expect(canReset({ workflow_type: "leave", inherited: false, configured: true }, null)).toBe(false);
    expect(canReset({ workflow_type: "timesheet", inherited: false, configured: false }, null)).toBe(false);
    expect(canReset({ workflow_type: "leave", inherited: false, configured: true }, 4)).toBe(true);
    expect(canReset({ workflow_type: "leave", inherited: true, configured: true }, 4)).toBe(false);
  });

  it("drops an employee whose level has no role", () => {
    const body = ruleSaveBody({
      workflow_type: "leave", l1_approver_role: 2, l2_approver_role: null,
      l1_approver_user: "u1", l2_approver_user: "u2",
    }, 7);
    expect(body).toEqual({
      workflow_type: "leave", branch: 7, l1_approver_role: 2, l1_approver_user: "u1",
      l2_approver_role: null, l2_approver_user: null,
    });
    expect(ruleSaveBody({
      workflow_type: "wfh", l1_approver_role: 2, l2_approver_role: 4,
      l1_approver_user: null, l2_approver_user: "u9",
    }, null)).toMatchObject({ branch: null, l2_approver_user: "u9" });
  });
});
