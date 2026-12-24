import type { ApprovalWorkflowType, GlobalApprovalRule } from "@/types/approvalMatrix";

/** The rules list for the company default (branch null) or one branch. */
export function rulesUrl(base: string, branch: number | null): string {
  return branch === null ? base : `${base}?branch=${branch}`;
}

/** Query for the employees holding a role; null until a role is chosen. */
export function approverQuery(roleId: number | null, branch: number | null): string | null {
  if (!roleId) return null;
  const q = new URLSearchParams({ role: String(roleId) });
  if (branch !== null) q.set("branch", String(branch));
  return q.toString();
}

export function sourceLabel(rule: Pick<GlobalApprovalRule, "inherited">): string {
  return rule.inherited ? "Company default" : "Branch rule";
}

/** PATCH body: no L2 role means no L2 employee either. */
export function ruleSaveBody(
  e: {
    workflow_type: ApprovalWorkflowType;
    l1_approver_role: number | null; l2_approver_role: number | null;
    l1_approver_user: string | null; l2_approver_user: string | null;
  },
  branch: number | null,
) {
  return {
    workflow_type:    e.workflow_type,
    branch,
    l1_approver_role: e.l1_approver_role,
    l1_approver_user: e.l1_approver_role ? e.l1_approver_user : null,
    l2_approver_role: e.l2_approver_role || null,
    l2_approver_user: e.l2_approver_role ? e.l2_approver_user : null,
  };
}
