// Late-arrival justification — an AttendanceCorrection with kind
// "late_justification" (backend apps/attendance/services_late_justification.py).

export type LateReason = "medical" | "transport" | "personal" | "other";

export type LateJustificationStatus = "pending" | "l2_pending" | "approved" | "rejected" | "resubmit";

/** One row from /attendance/corrections/ or /attendance/corrections/my/ (?kind=late_justification). */
export interface LateJustificationRow {
  id:                 string;
  kind:               "late_justification";
  employee_id:        string;            // employee code
  name:               string;
  department:         string;
  branch:             string;
  date:               string;            // YYYY-MM-DD
  original_in:        string | null;     // the real punch-in, never changed
  original_out:       string | null;
  reason:             LateReason | "";   // "" — raised automatically, not explained yet
  reason_label:       string;
  explanation:        string;
  status:             LateJustificationStatus;
  status_label:       string;
  l1_approver_name:   string | null;
  l1_status:          "approved" | "rejected" | "resubmit" | null;
  l1_remarks:         string;
  l2_approver_name:   string | null;
  l2_status:          "approved" | "rejected" | "resubmit" | null;
  l2_remarks:         string;
  can_action:         boolean;
  reviewed_by:        string | null;
  reviewed_at:        string | null;
  created_at:         string;
  has_document:       boolean;
  /** Only true for the employee and users with medical-proof access — the file is never linked otherwise. */
  can_view_document:  boolean;
  document_name:      string;
  proof_required:     boolean;
  missing_proof:      boolean;
  rejection_reason:   string;
  resubmission_count: number;
  resubmit_by:        string | null;
  can_resubmit:       boolean;
  late_excused:       boolean;
  attendance_status:  string | null;
  /** Raised by the system on the late Clock In (not submitted by the employee). */
  auto_raised:          boolean;
  /** Automatic request still open that the employee has not explained yet. */
  awaiting_explanation: boolean;
  /** The employee (viewer) may still add an explanation to it. */
  can_add_explanation:  boolean;
  /** Closed by the system — the day is no longer late. Shown instead of "Rejected". */
  closed_automatically: boolean;
  late_details:         LateDetails | null;
}

/** Shift and actual Clock In of the day, and how late it was (computed, nothing stored). */
export interface LateDetails {
  shift_start:          string;   // HH:MM
  shift_end:            string;
  grace_minutes:        number;
  clock_in:             string;
  late_by_minutes:      number;
  beyond_grace_minutes: number;
  late_by_label:        string;   // "25 min", "1h 05m"
  beyond_grace_label:   string;
}
