"use client";

// Disable / Enable Employee Account (directory action menu and employee record). While an account is disabled the employee cannot sign
// in and is left out of payroll, attendance, leave credit, notices, approvals and Project Budgeting; every record stays. A reason is
// required either way and goes to the audit log; the server re-checks every permission and guard.

import { useState } from "react";
import RefModal from "@/components/employees/RefModal";
import FieldError from "@/components/shared/FieldError";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useAccountAccessChange, type AccountAccessChange } from "@/hooks/useAccountAccess";

export interface AccountAccessTarget {
  uuid: string;
  name: string;
  code: string;
  department: string;
  designation: string;
  /** Current sign-in access, as the directory shows it. */
  isDisabled: boolean;
}

interface Props {
  target: AccountAccessTarget;
  change: AccountAccessChange;
  onClose: () => void;
  /** After the change is saved: refresh whatever shows the employee. */
  onChanged: () => void;
}

const REASON_MAX = 500;

export default function AccountAccessModal({ target, change, onClose, onChanged }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const { submit, isSaving, error } = useAccountAccessChange(target.uuid);
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState("");
  const isDisable = change === "disable";

  async function confirm() {
    if (!reason.trim()) {
      setReasonError(isDisable ? t("Enter the reason for disabling this account.") : t("Enter the reason for enabling this account."));
      return;
    }
    setReasonError("");
    const message = await submit(change, reason);
    if (message) {
      showToast(t(message), "success");
      onChanged();
      onClose();
    }
  }

  return (
    <RefModal
      title={isDisable ? t("Disable Employee") : t("Enable Employee")} accent={t("Account")}
      onClose={onClose} closeDisabled={isSaving}
      note={error ? <span role="alert" style={{ color: "var(--crit)" }}>{t(error)}</span> : null}
      actions={
        <>
          <button className="rvbtn ghost" type="button" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button className={`rvbtn ${isDisable ? "danger" : "pri"}`} type="button" onClick={confirm} disabled={isSaving}>
            {isSaving ? t("Saving…") : isDisable ? t("Disable Employee") : t("Enable Employee")}
          </button>
        </>
      }
    >
      <p style={{ margin: "0 0 14px", fontSize: 13.5, lineHeight: 1.55, color: "var(--ink-2)" }}>
        {isDisable
          ? t("Are you sure you want to disable this employee account? The employee can no longer sign in, and is left out of payroll, attendance, leave, notices, approvals and Project Budgeting until the account is enabled again. All records are kept.")
          : t("Enable this employee account? The employee can sign in again, and is included again in payroll, attendance, leave, notices, approvals and Project Budgeting.")}
      </p>
      {isDisable && (
        <p style={{ margin: "0 0 14px", fontSize: 12.5, lineHeight: 1.5, color: "var(--muted)" }}>
          {t("If this month's payroll is already calculated, recalculate it. Someone who is leaving still gets their final salary.")}
        </p>
      )}
      <dl className="acct-facts">
        <div><dt>{t("Employee name")}</dt><dd>{target.name}</dd></div>
        <div><dt>{t("Employee ID")}</dt><dd>{target.code || "—"}</dd></div>
        <div><dt>{t("Department")}</dt><dd>{target.department || "—"}</dd></div>
        <div><dt>{t("Designation")}</dt><dd>{target.designation || "—"}</dd></div>
        <div>
          <dt>{t("Current account status")}</dt>
          <dd><span className={`chip ${target.isDisabled ? "crit" : "ok"}`}>{target.isDisabled ? t("Disabled") : t("Enabled")}</span></dd>
        </div>
      </dl>
      <div className="f">
        <label htmlFor="account-access-reason">
          {isDisable ? t("Reason for disabling") : t("Reason for enabling")} <span className="req">*</span>
        </label>
        <textarea
          id="account-access-reason" className="finput" rows={3} maxLength={REASON_MAX} value={reason} disabled={isSaving}
          onChange={event => { setReason(event.target.value); if (reasonError) setReasonError(""); }}
          aria-invalid={reasonError ? true : undefined}
          style={{ height: "auto", padding: "8px 12px", resize: "vertical" }}
        />
        <FieldError message={reasonError} />
      </div>
    </RefModal>
  );
}
