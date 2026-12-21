"use client";

import { usePermission } from "@/hooks/usePermission";
import PerformanceHub from "./_components/PerformanceHub";
import ManagerAppraisalWorkspace from "./_components/ManagerAppraisalWorkspace";
import ApproverWorkspace from "./_components/ApproverWorkspace";

export default function PerformancePage() {
  const canManageCycles = usePermission("performance.manage_cycles");
  const canReviewTeam = usePermission("performance.review_team");
  const canApproveAppraisal = usePermission("employees.approve");
  const canDecideIncrement = usePermission("payroll.committee_approve");
  const canApplyIncrement = usePermission("payroll.edit");
  const canApprove = canApproveAppraisal || canDecideIncrement || canApplyIncrement;

  // HR / admins (performance.manage_cycles) get the full hub. A reviewer gets the appraisal review workspace, with their
  // approval inbox under it when they also approve. Someone who only approves gets the approval inbox. The server decides
  // what each of them may see and do.
  if (canManageCycles) return <PerformanceHub canApprove={canApprove} />;
  if (canReviewTeam) {
    return (
      <>
        <ManagerAppraisalWorkspace />
        {canApprove && <ApproverWorkspace />}
      </>
    );
  }
  return <ApproverWorkspace isStandalone />;
}
