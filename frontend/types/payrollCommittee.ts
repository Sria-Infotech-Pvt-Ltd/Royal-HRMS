// Payroll committee (L1) approval of a calculated payroll — backend apps/payroll/serializers_committee.py.
// Amounts arrive as decimal strings.

export type CommitteeDecisionChoice = "approve" | "send_back";

export interface CommitteeDecision {
  id: string;
  member_name: string;
  is_approved: boolean;
  note: string;
  payslip_count: number;
  net_pay_total: string;
  is_current: boolean;
  created_at: string;
}

interface CommitteeCycleHeader {
  cycle_id: string;
  cycle_start: string;
  cycle_end: string;
  pay_date: string;
  branch_name: string | null;
  status: string;
}

interface CommitteeProgress {
  is_enabled: boolean;
  required_approvals: number;
  approved_count: number;
  is_approved: boolean;
  approved_at: string | null;
  is_sent_back: boolean;
  /** Whether the person asking may approve or send back now; when not, decide_block_reason says why (server wording). */
  can_decide: boolean;
  decide_block_reason: string | null;
}

export interface CommitteeTotals {
  payslip_count: number;
  gross: string;
  deductions: string;
  net: string;
}

export interface CommitteePreviousCycle {
  cycle_start: string;
  payslip_count: number;
  net: string;
}

export interface CommitteeDepartmentRow {
  department: string;
  headcount: number;
  net: string;
}

export interface CommitteeStatus extends CommitteeCycleHeader, CommitteeProgress {
  decisions: CommitteeDecision[];
  /** Decisions on earlier calculations of this cycle, kept as history. */
  superseded_count: number;
  processed_by_name: string | null;
  processed_at: string | null;
  totals: CommitteeTotals;
  previous: CommitteePreviousCycle | null;
  departments: CommitteeDepartmentRow[];
}

export interface CommitteeQueueItem extends CommitteeCycleHeader, CommitteeProgress {
  payslip_count: number;
  net_total: string;
}
