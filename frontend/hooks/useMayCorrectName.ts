"use client";

import { usePermission } from "@/hooks/usePermission";

/** Who sees "Correct name". The server decides (services_name_correction.may_correct_name): an administrator, or HR who may both edit
 * employees and approve requests; never for one's own name. */
export function useMayCorrectName(): boolean {
  const isAdministrator = usePermission("settings.edit");
  const canEdit = usePermission("employees.edit");
  const canApprove = usePermission("employees.approve");
  return isAdministrator || (canEdit && canApprove);
}
