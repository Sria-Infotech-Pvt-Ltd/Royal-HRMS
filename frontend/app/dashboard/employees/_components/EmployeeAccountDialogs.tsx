"use client";

// Opens the sign-in dialog chosen from an employee's action menu (directory row or employee record).

import type { AccountDialog } from "@/hooks/useEmployeeAccountMenu";
import AccountAccessModal, { type AccountAccessTarget } from "./AccountAccessModal";
import ChangePasswordModal from "@/components/employees/ChangePasswordModal";

interface Props {
  dialog: AccountDialog | null;
  target: AccountAccessTarget;
  onClose: () => void;
  /** After disabling or enabling: refresh what shows the employee. */
  onChanged: () => void;
}

export default function EmployeeAccountDialogs({ dialog, target, onClose, onChanged }: Props) {
  if (dialog === "change") return <ChangePasswordModal employeeUuid={target.uuid} onClose={onClose} />;
  if (dialog === "disable" || dialog === "enable") {
    return <AccountAccessModal target={target} change={dialog} onClose={onClose} onChanged={onChanged} />;
  }
  return null;
}
