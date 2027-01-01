// Managers and approvers of an employee (backend: services_manager_line.py). The reporting manager, L1 and L2 follow the organisation
// chart; only the dotted-line manager and the HR approver are chosen by hand.

/** The lists the server offers; "l2" is its name for the HR approver. */
export type ApproverRole = "dotted_line" | "l2";

/** Someone offered in a dropdown, or named on a screen. `id` and the detail fields are absent in the employee-facing form. */
export interface PersonRef {
  id?: string;
  employee_id?: string;
  full_name: string;
  role: string;
  branch?: string;
  is_active?: boolean;
}

export interface ApproverOption extends PersonRef {
  id: string;
  employee_id: string;
  department: string;
}

/** The global approval rule for leave: what L1 and L2 are called and who they come from. */
export interface ApprovalRuleSummary { l1: string; l2: string; l1_kind: string; l2_kind: string }

export interface ApproverOptionsPage { results: ApproverOption[]; rule: ApprovalRuleSummary }

export type StageStatus = "assigned" | "skipped" | "missing";

export interface ApprovalStage {
  stage: "l1" | "l2";
  label: string;
  status: StageStatus;
  user: PersonRef | null;
  note: string;
  /** In what role this person decides: "dotted_line_manager", "reporting_manager", "next_manager" or "" for any other. */
  approver_role?: string;
}

export interface ApprovalChain {
  workflow: string;
  /** Always from the organisation chart. */
  reporting_manager: PersonRef | null;
  dotted_line_manager: PersonRef | null;
  stages: ApprovalStage[];
  warnings: string[];
  blocking: string[];
  can_submit: boolean;
}

/** Who a role falls to; `message` says why it is nobody, or whose seat it is taken from. */
export interface AutomaticApprover { user: PersonRef | null; message: string }

export interface AutomaticApprovers { reporting_manager: AutomaticApprover; l1: AutomaticApprover; l2: AutomaticApprover }

export interface ApproverAssignments {
  employee: { id: string; employee_id: string; full_name: string };
  can_edit: boolean;
  dotted_line_manager: { assigned: PersonRef | null };
  hr_approver: { assigned: PersonRef | null };
  automatic: AutomaticApprovers;
  rule: ApprovalRuleSummary;
  chain: ApprovalChain;
}

/** The choices as the forms hold them: "" means "not chosen". */
export interface ApproverSelection {
  dotted_line_manager_id: string;
  hr_id: string;
}

export const EMPTY_APPROVER_SELECTION: ApproverSelection = { dotted_line_manager_id: "", hr_id: "" };
