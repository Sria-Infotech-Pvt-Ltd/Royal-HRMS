"use client";

// The password this administrator has just assigned to an employee, while it may still be shown (lib/oneTimePasswords), else
// null. `isCurrent` is the server's word that this change's password still signs the employee in.

import { useCallback, useSyncExternalStore } from "react";
import { getStoredUser } from "@/lib/auth";
import { onOneTimePasswordsChange, readOneTimePassword, type OneTimePassword } from "@/lib/oneTimePasswords";

export function useOneTimePassword(employeeUuid: string, changeId: string | null, isCurrent: boolean): OneTimePassword | null {
  const read = useCallback(
    () => (isCurrent ? readOneTimePassword(employeeUuid, changeId, getStoredUser()?.userId) : null),
    [employeeUuid, changeId, isCurrent],
  );
  return useSyncExternalStore(onOneTimePasswordsChange, read, () => null);
}
