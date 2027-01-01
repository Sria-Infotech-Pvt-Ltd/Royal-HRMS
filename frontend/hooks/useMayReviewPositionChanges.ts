import { usePermission } from "@/hooks/usePermission";

/** HR approvers (who also edit employees) and HR Admin decide requests for a new position. The server checks it again. */
export function useMayReviewPositionChanges(): boolean {
  const canApprove = usePermission("employees.approve");
  const canEditEmployees = usePermission("employees.edit");
  const isWorkflowAdmin = usePermission("settings.edit");
  return (canApprove && canEditEmployees) || isWorkflowAdmin;
}
