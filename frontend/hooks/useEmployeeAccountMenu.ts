"use client";

// The sign-in actions an administrator may take on one employee: Disable or Enable Employee, and Change Password (the
// administrator sets the new password directly; the old Reset Password action was removed). Offered
// only to someone who may manage accounts (Employees: reset password AND edit, the server's own rule), never on their own
// row, and not for someone who has left (their sign-in ended with their employment). The server re-checks everything,
// including a target holding higher access.

import { useState } from "react";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { usePermission } from "@/hooks/usePermission";

export type AccountDialog = "disable" | "enable" | "change";

export interface AccountMenuAction {
  label: string;
  icon: string;
  tone?: "default" | "warn" | "danger" | "success";
  onClick: () => void;
}

interface AccountMenuEmployee {
  uuid?: string;
  loginDisabled?: boolean;
  /** The person has left (is_active false). */
  isExited: boolean;
}

export function useEmployeeAccountMenu(employee: AccountMenuEmployee) {
  const user = useCurrentUser();
  const canResetPasswords = usePermission("employees.reset_password");
  const canEdit = usePermission("employees.edit");
  const [dialog, setDialog] = useState<AccountDialog | null>(null);
  const isSelf = !!user && !!employee.uuid && user.userId === employee.uuid;
  const isAvailable = canResetPasswords && canEdit && !!employee.uuid && !isSelf && !employee.isExited;

  const actions: AccountMenuAction[] = isAvailable
    ? [
        employee.loginDisabled
          ? { label: "Enable Employee", icon: "ti-lock-open", tone: "success", onClick: () => setDialog("enable") }
          : { label: "Disable Employee", icon: "ti-lock", tone: "danger", onClick: () => setDialog("disable") },
        { label: "Change Password", icon: "ti-password", onClick: () => setDialog("change") },
      ]
    : [];

  return { actions, dialog, openDialog: setDialog, closeDialog: () => setDialog(null), isAvailable };
}
