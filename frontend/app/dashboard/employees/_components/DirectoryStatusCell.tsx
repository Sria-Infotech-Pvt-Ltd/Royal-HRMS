"use client";

// The Status column: the status pill, what else needs saying about the person's employment, and the onboarding invitation.

import { useState } from "react";
import StatusPill, { type StatusPillTone } from "@/components/employees/StatusPill";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { lifecycleNote } from "@/lib/employeeLifecycle";
import { canResendOnboardingEmail, directoryStatusLabel, fullName, statusBadgeLabel, type Employee, type StatusBadgeLabel } from "../_data";
import OnboardingHistoryModal from "./OnboardingHistoryModal";

const STATUS_TONE: Record<StatusBadgeLabel, StatusPillTone> = {
  Active: "success", Onboarding: "warn", "Awaiting activation": "warn", "Notice Period": "error", Exited: "neutral", Disabled: "error",
};

const LIFECYCLE_TONE = { info: "var(--info)", warn: "var(--warn)", crit: "var(--crit)" } as const;

interface Props {
  employee: Employee;
  canEdit: boolean;
  onChanged: () => void;
}

export default function DirectoryStatusCell({ employee: e, canEdit, onChanged }: Props) {
  const t = useT();
  const canManageOnboarding = usePermission("employees.reset_password") && canEdit;
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const rowStatus = directoryStatusLabel(e);   // employment (notice period, probation); the badge shows a disabled sign-in
  const badge = statusBadgeLabel(e);
  const lifecycle = lifecycleNote(e.employmentStage, e.dateOfJoining, e.accountLocked === true);
  const pill = <StatusPill label={t(badge)} tone={STATUS_TONE[badge]} />;
  return (
    <>
      {canResendOnboardingEmail(badge) && e.uuid ? (
        // Its own click area: a click on the pill, or anywhere inside the dialog it opens (React hands portal clicks up to
        // the row), must not also open the employee's detail panel, which the whole row does on click.
        <div onClick={ev => ev.stopPropagation()}>
          {canManageOnboarding ? (
            <button
              type="button" onClick={() => setIsHistoryOpen(true)} aria-label={t("Onboarding history for {name}", { name: fullName(e) })}
              title={t("Onboarding history, and resend the invitation email")}
              style={{ background: "none", border: 0, padding: 0, cursor: "pointer" }}
            >
              {pill}
            </button>
          ) : pill}
          {/* Always there for someone who is still onboarding, whether the email was sent, opened, expired or failed. Without
              the permission it is shown but switched off, with the reason, instead of silently missing. */}
          <button
            type="button" disabled={!canManageOnboarding} onClick={() => setIsHistoryOpen(true)} aria-label={t("Resend invite to {name}", { name: fullName(e) })}
            title={canManageOnboarding ? t("Send this person a fresh onboarding email") : t("You need permission to manage onboarding invites (Employees: reset password and edit).")}
            style={{ display: "block", marginTop: 3, padding: 0, border: 0, background: "none", fontSize: 11.5, fontWeight: 700, color: canManageOnboarding ? "var(--primary)" : "var(--faint)", cursor: canManageOnboarding ? "pointer" : "not-allowed" }}
          >
            <i className="ti ti-mail-forward" aria-hidden="true" /> {t("Resend invite")}
          </button>
          {isHistoryOpen && canManageOnboarding && (
            <OnboardingHistoryModal employeeUuid={e.uuid} employeeName={fullName(e)} onClose={() => setIsHistoryOpen(false)} onChanged={onChanged} />
          )}
        </div>
      ) : (
        <span title={badge === "Disabled" ? t("Sign-in is disabled. Employment is unchanged.") : undefined}>{pill}</span>
      )}
      {lifecycle && <div className="text-[11px]" style={{ color: LIFECYCLE_TONE[lifecycle.tone], marginTop: 2 }}>{lifecycle.text}</div>}
      {rowStatus === "Active" && e.employmentStatus === "probation" && (
        <div className="text-[11px]" style={{ color: "var(--muted)", marginTop: 2 }}>{t("On probation")}</div>
      )}
    </>
  );
}
