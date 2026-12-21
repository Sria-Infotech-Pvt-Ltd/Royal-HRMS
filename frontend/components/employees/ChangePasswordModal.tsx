"use client";

// Change Password, from Employees > Actions (directory row and employee record) and from Organization > Admin Changed Employee
// Passwords. The administrator types the employee's new password twice (Show / Hide on each); name, employee ID and registered e-mail
// are shown read-only. No old password, OTP, link or temporary password: the new one works at once and is not changed at the
// next sign-in. The server applies the password rules and answers with its own message, shown as it is.
// After a success the password is shown with Copy Password (NewPasswordReveal). With `isSimple` (Admin Changed Employee Passwords)
// the form is only the name, the ID and the two fields, and the caller closes the dialog and shows the result in its own table.

import { useState } from "react";
import RefModal from "@/components/employees/RefModal";
import PasswordField from "@/components/employees/PasswordField";
import NewPasswordReveal from "@/components/employees/NewPasswordReveal";
import { useT } from "@/hooks/useI18n";
import { useAdminChangePassword } from "@/hooks/useAdminChangePassword";
import type { AdminChangePasswordOutcome } from "@/types/accountAccess";

const SIMPLE_WIDTH = 460;

interface Props {
  employeeUuid: string;
  onClose: () => void;
  /** After a successful change: refresh what lists password changes. */
  onChanged?: (outcome: AdminChangePasswordOutcome) => void;
  isSimple?: boolean;
}

export default function ChangePasswordModal({ employeeUuid, onClose, onChanged, isSimple = false }: Props) {
  const t = useT();
  const change = useAdminChangePassword(employeeUuid);
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [formError, setFormError] = useState("");
  const employee = change.employee;

  if (change.result && !isSimple) {
    return (
      <RefModal title={t("Change")} accent={t("Password")} onClose={onClose}
        subtitle={employee ? `${employee.full_name} · ${employee.employee_id ?? "—"}` : undefined}
        actions={<button className="rvbtn pri" type="button" onClick={onClose}>{t("Close")}</button>}>
        <div className="alert alert-success" role="status"><i className="ti ti-circle-check" aria-hidden /> {t(change.result.message)}</div>
        <NewPasswordReveal password={password} />
        {!change.result.emailSent && (
          <div className="alert alert-warn">{t("The email telling the employee could not be sent. Check Email Logs.")}</div>
        )}
      </RefModal>
    );
  }

  async function confirm() {
    let problem = "";
    if (!password || !confirmPassword) problem = t("Enter the new password in both fields.");
    else if (password !== confirmPassword) problem = t("The two passwords do not match.");
    setFormError(problem);
    if (problem) return;
    const outcome = await change.submit(password, confirmPassword);
    if (outcome) {
      setConfirmPassword("");
      onChanged?.(outcome);
    }
  }

  return (
    <RefModal
      title={t("Change")} accent={t("Password")} onClose={onClose} closeDisabled={change.isSaving}
      maxWidth={isSimple ? SIMPLE_WIDTH : undefined}
      subtitle={employee && !isSimple ? `${employee.full_name} · ${employee.employee_id ?? "—"}` : undefined}
      note={(formError || change.error) ? <span role="alert" style={{ color: "var(--crit)" }}>{formError || t(change.error ?? "")}</span> : null}
      actions={
        <>
          <button className="rvbtn ghost" type="button" onClick={onClose} disabled={change.isSaving}>{t("Cancel")}</button>
          <button className="rvbtn pri" type="button" onClick={confirm} disabled={change.isSaving || !employee}>
            {change.isSaving ? t("Changing…") : t("Change Password")}
          </button>
        </>
      }
    >
      {change.loading && !employee && <p style={{ color: "var(--muted)" }}>{t("Loading…")}</p>}
      {change.loadError && <div className="alert alert-error">{t(change.loadError)}</div>}
      {employee && (
        <>
          <dl className="acct-facts">
            <div><dt>{t("Employee name")}</dt><dd>{employee.full_name}</dd></div>
            <div><dt>{t("Employee ID")}</dt><dd>{employee.employee_id || "—"}</dd></div>
            {!isSimple && <div><dt>{t("Registered email")}</dt><dd>{employee.email}</dd></div>}
          </dl>
          {employee.account_access === "disabled" && (
            <div className="alert alert-warn">{t("This account is disabled. Changing the password does not enable it.")}</div>
          )}
          <div className={isSimple ? "actform" : "g2"}>
            <PasswordField id="change-new-password" label={t("New password")} value={password} onChange={setPassword}
                           disabled={change.isSaving} required autoComplete="new-password" />
            <PasswordField id="change-confirm-password" label={t("Confirm new password")} value={confirmPassword}
                           onChange={setConfirmPassword} disabled={change.isSaving} required autoComplete="new-password" />
          </div>
          {!isSimple && (
            <p style={{ fontSize: 12.5, color: "var(--muted)" }}>
              {t("The employee can sign in with this password at once, on web and mobile, and is signed out everywhere else. They are emailed that an administrator changed their password; the password itself is never emailed.")}
            </p>
          )}
        </>
      )}
    </RefModal>
  );
}
