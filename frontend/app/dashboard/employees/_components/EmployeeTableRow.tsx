"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import { canResendOnboardingEmail, directoryStatusLabel, fullName, initials, personAvatarTint, reportingManagerDisplay, statusBadgeLabel, type Employee, type StatusBadgeLabel } from "../_data";
import type { StatusPillTone } from "@/components/employees/StatusPill";
import Avatar from "./Avatar";
import EmployeeRowActionsMenu, { type RowAction } from "./EmployeeRowActionsMenu";
import OnboardingHistoryModal from "./OnboardingHistoryModal";
import PerformActionModal from "./PerformActionModal";
import StatusPill from "@/components/employees/StatusPill";
import { formatDateSlash } from "@/lib/formatDate";
import { lifecycleNote } from "@/lib/employeeLifecycle";
import { usePermission } from "@/hooks/usePermission";
import { useEmployeeAccountMenu } from "@/hooks/useEmployeeAccountMenu";
import type { ActionType } from "./PerformActionFields/types";
import EmployeeAccountDialogs from "./EmployeeAccountDialogs";

// The Employee Directory reference shows dd/mm/yyyy, so the table (like its drawer) uses the slash style.
function slashDate(iso: string | null | undefined): string {
  return formatDateSlash(iso) || "—";
}

const STATUS_TONE: Record<StatusBadgeLabel, StatusPillTone> = {
  Active: "success", Onboarding: "warn", "Awaiting activation": "warn", "Notice Period": "error", Exited: "neutral", Disabled: "error",
};

const LIFECYCLE_TONE = { info: "var(--info)", warn: "var(--warn)", crit: "var(--crit)" } as const;

interface Props {
  employee: Employee;
  canEditOnboarding: boolean;
  canEdit: boolean;
  toggling: boolean;
  onOpen: (id: string) => void;
  onToggleStatus: (employee: Employee) => void;
  /** Refetches the directory after a "Perform an action" apply. */
  onActionApplied: () => void;
}

export default function EmployeeTableRow({ employee: e, canEditOnboarding, canEdit, toggling, onOpen, onToggleStatus, onActionApplied }: Props) {
  const t = useT();
  const router = useRouter();
  const rowStatus = directoryStatusLabel(e);   // employment (notice period, probation); the badge shows a disabled sign-in
  const badge = statusBadgeLabel(e);
  const lifecycle = lifecycleNote(e.employmentStage, e.dateOfJoining, e.accountLocked === true);
  const canManageOnboarding = usePermission("employees.reset_password") && canEdit;
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const isExited = e.status === "inactive";
  const tint = personAvatarTint(e.id);
  const [showActionModal, setShowActionModal] = useState(false);
  // A Reporting Manager has no employees.edit but may raise an action for approval.
  const canRaiseAction = usePermission("employees.raise_action");
  const canConfirm = usePermission("employees.confirm");
  const [initialActionType, setInitialActionType] = useState<ActionType | undefined>();
  // Disable / Enable Employee and Reset Password: sign-in only, for account administrators (not on their own row).
  const accountMenu = useEmployeeAccountMenu({ uuid: e.uuid, loginDisabled: e.loginDisabled, isExited });

  const actions: RowAction[] = [
    { label: "View", icon: "ti-eye", onClick: () => onOpen(e.id) },
    ...(canConfirm && e.status === "active" && e.employmentStatus === "probation"
      ? [{
          label: "Confirm probation",
          icon: "ti-user-check",
          tone: "success" as const,
          onClick: () => {
            setInitialActionType("confirmation");
            setShowActionModal(true);
          },
        }]
      : []),
    ...(canEditOnboarding && e.needsOnboardingData
      ? [{ label: "Complete onboarding", icon: "ti-clipboard-check", tone: "warn", onClick: () => router.push(`/dashboard/employees/${e.id}/onboarding`) } satisfies RowAction]
      : []),
    // Replaces the old standalone "Deactivate" toggle — Separation (inside
    // the unified modal below) is the real offboarding path; a manually
    // reactivated/deactivated account outside that flow is still available
    // for admins directly on the Employee Detail page if ever needed.
    ...((canEdit || canRaiseAction) && !isExited
      ? [{
          label: "Perform an action",
          icon: "ti-bolt",
          onClick: () => {
            setInitialActionType(undefined);
            setShowActionModal(true);
          },
        } satisfies RowAction]
      : []),
    ...(canEdit && isExited
      ? [{ label: "Activate", icon: "ti-user-check", tone: "success", onClick: () => onToggleStatus(e) } satisfies RowAction]
      : []),
    ...accountMenu.actions,
  ];

  return (
    <div className="tr grid-cols-emp" onClick={() => onOpen(e.id)}>
      <div className="who emp-who">
        <div style={isExited ? { filter: "grayscale(1)", opacity: 0.65 } : undefined}>
          <Avatar text={initials(e.firstName, e.lastName)} size={32} color={tint.bg} textColor={tint.text} shape="square" className="av" photoUrl={e.photoUrl} />
        </div>
        <div className="min-w-0">
          <div className="n truncate">{fullName(e)}{e.hasEditDraft && <span className="ml-2 rounded px-1.5 py-0.5 text-[10px] font-semibold align-middle" style={{ background: "var(--amber-bg, #fef3c7)", color: "var(--amber-ink, #92400e)" }} title={t("You have unsaved draft changes for this employee")}>{t("Draft")}</span>}</div>
          <div className="i truncate">{e.code}</div>
        </div>
      </div>
      <div data-label={t("Position")} className="text-[13px] whitespace-nowrap" style={{ color: "var(--ink)" }}>{e.designation || "—"}</div>
      <div data-label={t("Department")} className="dept whitespace-nowrap">
        <div className="text-[13.5px] font-semibold" style={{ color: "var(--ink)" }}>{e.orgUnitName || e.department || "—"}</div>
        {e.orgUnitParentName && <div className="u">{e.orgUnitParentName}</div>}
      </div>
      {/* Employment type (Permanent, Contract...): kept apart from the Status column and from probation. */}
      <div data-label={t("Employment Type")} className="text-[13px] whitespace-nowrap" style={{ color: "var(--ink)" }}>
        {e.employeeType ? t(e.employeeType) : <span style={{ color: "var(--faint)" }}>{t("Not assigned")}</span>}
      </div>
      <div data-label={t("Location")} className="text-[13px] whitespace-nowrap" style={{ color: "var(--ink)" }}>
        {e.location || <span style={{ color: "var(--faint)" }}>—</span>}
      </div>
      <div data-label={t("Status")}>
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
                <StatusPill label={t(badge)} tone={STATUS_TONE[badge]} />
              </button>
            ) : (
              <StatusPill label={t(badge)} tone={STATUS_TONE[badge]} />
            )}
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
              <OnboardingHistoryModal employeeUuid={e.uuid} employeeName={fullName(e)} onClose={() => setIsHistoryOpen(false)} onChanged={onActionApplied} />
            )}
          </div>
        ) : (
          <span title={badge === "Disabled" ? t("Sign-in is disabled. Employment is unchanged.") : undefined}><StatusPill label={t(badge)} tone={STATUS_TONE[badge]} /></span>
        )}
        {lifecycle && (
          <div className="text-[11px]" style={{ color: LIFECYCLE_TONE[lifecycle.tone], marginTop: 2 }}>{lifecycle.text}</div>
        )}
        {rowStatus === "Active" && e.employmentStatus === "probation" && (
          <div className="text-[11px]" style={{ color: "var(--muted)", marginTop: 2 }}>{t("On probation")}</div>
        )}
      </div>
      <div data-label={t("Joined")} className="text-[13px] whitespace-nowrap" style={{ color: "var(--muted)" }}>{slashDate(e.dateOfJoining)}</div>
      <div data-label={t("Reporting Manager")} className="text-[13px] whitespace-nowrap">
        {rowStatus === "Notice Period" || isExited
          ? <span className="mgr" style={{ color: "var(--crit)", fontStyle: "italic" }}>{t("Last day {date}", { date: slashDate(e.lastWorkingDay) })}</span>
          : e.reportingManagerName
            ? <span className="mgr" style={{ color: "var(--ink)" }}>{e.reportingManagerName}</span>
            : <span className="mgr none">{reportingManagerDisplay(e.reportingManagerName, e.noManagerByDesign)}</span>
        }
      </div>
      <div className="emp-actions" onClick={ev => ev.stopPropagation()}>
        <EmployeeRowActionsMenu actions={actions.map(a => ({ ...a, onClick: toggling ? () => {} : a.onClick }))} />
        {showActionModal && (
          <PerformActionModal
            employee={e}
            initialActionType={initialActionType}
            onClose={() => {
              setShowActionModal(false);
              setInitialActionType(undefined);
            }}
            onApplied={onActionApplied}
          />
        )}
        {accountMenu.dialog && e.uuid && (
          <EmployeeAccountDialogs
            dialog={accountMenu.dialog} onClose={accountMenu.closeDialog} onChanged={onActionApplied}
            target={{
              uuid: e.uuid, name: fullName(e), code: e.code, department: e.orgUnitName || e.department,
              designation: e.designation, isDisabled: e.loginDisabled === true,
            }}
          />
        )}
      </div>
    </div>
  );
}
