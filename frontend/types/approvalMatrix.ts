export type ApprovalWorkflowType = "leave" | "expense" | "attendance_correction" | "wfh" | "timesheet";

export interface WorkflowMatrixRow {
  workflow_type:     ApprovalWorkflowType;
  workflow_label:    string;
  l1_approver_role:  number | null;
  l1_approver_label: string;
  l1_approver_id:    string | null;
  l1_approver_name:  string | null;
  l1_is_override:    boolean;
  l2_approver_role:  number | null;
  l2_approver_label: string;
  l2_approver_id:    string | null;
  l2_approver_name:  string | null;
  l2_is_override:    boolean;
}

export interface GlobalApprovalRule {
  workflow_type:     ApprovalWorkflowType;
  workflow_label:    string;
  l1_approver_role:  number | null;
  l1_approver_label: string;
  l2_approver_role:  number | null;
  l2_approver_label: string;
  // Optional specific employee per level (empty = the role decides).
  l1_approver_user?:      string | null;
  l1_approver_user_name?: string;
  l2_approver_user?:      string | null;
  l2_approver_user_name?: string;
  // Branch rules: branch id (null = company default); inherited = the branch
  // has no rule of its own for this workflow, so the company default applies.
  branch?:    number | null;
  inherited?: boolean;
  can_edit?:  boolean;
  // false = no rule at all for this workflow (Timesheet: the reporting manager approves).
  configured?: boolean;
}

export interface ApprovalRuleOptions {
  manages_default: boolean;
  branches: { id: number; name: string; code: string }[];
}

export interface ApprovalRuleApprover {
  id:          string;
  name:        string;
  employee_id: string;
  branch:      string;
}
