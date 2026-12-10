"use client";

// The sign-off box under a cycle's attendance: a note, the self-attestation tick and the approve button. In "onBehalf" mode a
// super admin closes L1 for the managers who have not signed yet (backend apps/payroll/attendance_override.py), with no
// self-attestation because it is not a sign-off of their own team. A super admin's approval at any level needs a reason
// (backend signoff.approval_reason_required), shown as a starred "Reason" field; for everyone else the note stays optional.
import { useId } from "react";
import { useT } from "@/hooks/useI18n";

export type ApprovalMode = "own" | "noManagers" | "onBehalf" | "l2";

/** Same limit as the backend (attendance_override.MAX_REASON_LENGTH), for every approval note. */
export const MAX_APPROVAL_NOTE = 1000;

interface Props {
  mode: ApprovalMode;
  pendingManagers: number;
  /** The server says this person's approval needs a reason (a super admin). */
  isReasonRequired: boolean;
  comment: string;
  onCommentChange: (value: string) => void;
  isSelfApproved: boolean;
  onSelfApprovedChange: (value: boolean) => void;
  isApproving: boolean;
  onApprove: () => void;
}

export default function AttendanceApprovalFooter({
  mode, pendingManagers, isReasonRequired, comment, onCommentChange, isSelfApproved, onSelfApprovedChange, isApproving, onApprove,
}: Props) {
  const t = useT();
  const noteId = useId();
  const isOnBehalf = mode === "onBehalf";
  const isRequired = isReasonRequired || isOnBehalf;
  const heading = {
    own: t("Your sign-off is required — review your team's attendance and approve"),
    noManagers: t("No managers have team-lead rights configured for this cycle — HR/Admin can approve L1 directly"),
    onBehalf: t("Super admin: approve L1 on behalf of the {count} manager(s) who have not signed off yet", { count: pendingManagers }),
    l2: t("HR (L2) — Final sign-off on attendance"),
  }[mode];
  const buttonLabel = mode === "l2" ? t("Approve L2 Attendance") : isOnBehalf ? t("Approve L1 on the managers' behalf") : t("Approve L1 Attendance");
  const isMissingReason = isRequired && !comment.trim();
  const placeholder = isOnBehalf ? t("Reason for approving on the managers' behalf (required)…")
    : isRequired ? t("Reason for your approval (required)…")
    : t("Add approval note (optional)…");

  return (
    <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", background: "var(--bg)", display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>
        <i className={`ti ${isOnBehalf ? "ti-shield-lock" : "ti-user-check"}`} style={{ marginRight: 6, color: "var(--primary)" }} />
        {heading}
      </div>
      {isOnBehalf && (
        <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
          {t("Each manager is told, and your reason is kept in the audit log.")}
        </div>
      )}
      {isRequired && (
        <label className="field-label" htmlFor={noteId}>
          {t("Reason")} <span style={{ color: "var(--error)" }}>*</span>
        </label>
      )}
      <textarea
        id={noteId}
        className="field-input"
        rows={2}
        placeholder={placeholder}
        aria-label={isRequired ? undefined : t("Add approval note (optional)…")}
        required={isRequired}
        aria-required={isRequired}
        maxLength={MAX_APPROVAL_NOTE}
        value={comment}
        onChange={e => onCommentChange(e.target.value)}
        style={{ resize: "vertical" }}
      />
      {!isOnBehalf && (
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12, color: "var(--on-variant)", cursor: "pointer" }}>
          <input type="checkbox" checked={isSelfApproved} onChange={e => onSelfApprovedChange(e.target.checked)} />
          {t("I also confirm my own attendance for this period is accurate (self-attested)")}
        </label>
      )}
      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <button className="btn btn-filled" onClick={onApprove} disabled={isApproving || isMissingReason}>
          {isApproving
            ? <><i className="ti ti-loader-2 animate-spin" /> {t("Approving…")}</>
            : <><i className="ti ti-check" /> {buttonLabel}</>}
        </button>
      </div>
    </div>
  );
}
