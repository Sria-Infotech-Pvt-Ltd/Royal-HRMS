"use client";

import { useState } from "react";
import { createPortal } from "react-dom";
import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import { fullName, initials, personAvatarTint, type Employee } from "../_data";
import ViewablePhoto from "@/components/photo/ViewablePhoto";
import Avatar from "./Avatar";
import DirectoryCell from "./DirectoryCell";
import EmployeeRowActionsMenu, { type RowAction } from "./EmployeeRowActionsMenu";
import PerformActionModal from "./PerformActionModal";
import { columnLabel, STANDARD_COLUMNS, type FieldsByKey } from "@/lib/employeeDirectory";
import { usePermission } from "@/hooks/usePermission";
import { useEmployeeAccountMenu } from "@/hooks/useEmployeeAccountMenu";
import type { ActionType } from "./PerformActionFields/types";
import EmployeeAccountDialogs from "./EmployeeAccountDialogs";

const NO_FIELDS: FieldsByKey = new Map();

interface Props {
  employee: Employee;
  /** The columns between the name and the action menu. */
  columns?: string[];
  fields?: FieldsByKey;
  canEditOnboarding: boolean;
  canEdit: boolean;
  toggling: boolean;
  onOpen: (id: string) => void;
  onToggleStatus: (employee: Employee) => void;
  /** Refetches the directory after a "Perform an action" apply. */
  onActionApplied: () => void;
}

export default function EmployeeTableRow({
  employee: e, columns = STANDARD_COLUMNS, fields = NO_FIELDS, canEditOnboarding, canEdit, toggling, onOpen, onToggleStatus, onActionApplied,
}: Props) {
  const t = useT();
  const router = useRouter();
  const isExited = e.status === "inactive";
  const tint = personAvatarTint(e.id);
  const [showActionModal, setShowActionModal] = useState(false);
  // A Reporting Manager has no employees.edit but may raise an action for approval.
  const canRaiseAction = usePermission("employees.raise_action");
  const canConfirm = usePermission("employees.confirm");
  const [initialActionType, setInitialActionType] = useState<ActionType | undefined>();
  // Disable / Enable Employee and Reset Password: for account administrators (not on their own row).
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
          <ViewablePhoto name={fullName(e)} photoUrl={e.photoUrl}>
            <Avatar text={initials(e.firstName, e.lastName)} size={32} radius={16} color={tint.bg} textColor={tint.text} className="av" photoUrl={e.photoUrl} />
          </ViewablePhoto>
        </div>
        <div className="min-w-0">
          <div className="n truncate">{fullName(e)}{e.hasEditDraft && <span className="ml-2 rounded px-1.5 py-0.5 text-[10px] font-semibold align-middle" style={{ background: "var(--amber-bg, #fef3c7)", color: "var(--amber-ink, #92400e)" }} title={t("You have unsaved draft changes for this employee")}>{t("Draft")}</span>}</div>
          <div className="i truncate">{e.code}</div>
        </div>
      </div>
      {columns.map(column => (
        <DirectoryCell key={column} column={column} label={t(columnLabel(column, fields))} field={fields.get(column)} employee={e} canEdit={canEdit} onChanged={onActionApplied} />
      ))}
      <div className="emp-actions" onClick={ev => ev.stopPropagation()}>
        <EmployeeRowActionsMenu actions={actions.map(a => ({ ...a, onClick: toggling ? () => {} : a.onClick }))} />
        {/* On the page body: this column stays in view while the table scrolls sideways, which would trap a dialog drawn inside it. */}
        {showActionModal && createPortal(
          <PerformActionModal
            employee={e}
            initialActionType={initialActionType}
            onClose={() => {
              setShowActionModal(false);
              setInitialActionType(undefined);
            }}
            onApplied={onActionApplied}
          />,
          document.body,
        )}
        {accountMenu.dialog && e.uuid && createPortal(
          <EmployeeAccountDialogs
            dialog={accountMenu.dialog} onClose={accountMenu.closeDialog} onChanged={onActionApplied}
            target={{
              uuid: e.uuid, name: fullName(e), code: e.code, department: e.orgUnitName || e.department,
              designation: e.designation, isDisabled: e.loginDisabled === true,
            }}
          />,
          document.body,
        )}
      </div>
    </div>
  );
}
