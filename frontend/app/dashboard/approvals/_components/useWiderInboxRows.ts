"use client";

// Rows of the My Approvals overview for approvals that live outside Team Approvals: position changes, appraisals with their increments,
// and onboarding. Each count is what that workflow's own API returns for the signed-in person; null means the row shows no number.

import { useRouter } from "next/navigation";
import { useApprovalQueue } from "@/hooks/useApprovalQueue";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useMayReviewPositionChanges } from "@/hooks/useMayReviewPositionChanges";
import { usePermission } from "@/hooks/usePermission";
import { NEWEST_FIRST, NO_FILTERS, positionChangesUrl } from "@/lib/positionChange";
import type { PositionChangePage } from "@/types/positionChange";
import type { InboxRow } from "./inboxRow";

const ONBOARDING_APPROVALS_PATH = "/dashboard/candidate-review?tab=onboarding";

interface WiderInboxAccess { canSeePositionChanges: boolean; canApproveAppraisals: boolean }

export function useWiderInboxRows({ canSeePositionChanges, canApproveAppraisals }: WiderInboxAccess): InboxRow[] {
  const t = useT();
  const router = useRouter();
  const mayReview = useMayReviewPositionChanges();
  const canApproveOnboarding = usePermission("onboarding.approve");
  const requests = useFetch<PositionChangePage>(canSeePositionChanges && mayReview ? positionChangesUrl("approvals", { ...NO_FILTERS, status: "pending_hr" }, NEWEST_FIRST, 1) : null);
  const appraisals = useApprovalQueue(canApproveAppraisals);
  const waitingChanges = mayReview ? requests.data?.count ?? 0 : null;
  const waitingAppraisals = appraisals.data?.count ?? 0;

  return [
    ...(canSeePositionChanges ? [{
      key: "position_changes", label: t("Position Changes"),
      scope: mayReview ? t("Requests from reporting managers to move an employee to another position.") : t("The requests for a new position you raised, and what became of them."),
      pending: waitingChanges, mine: waitingChanges, section: "position_changes" as const,
    }] : []),
    ...(canApproveAppraisals ? [{
      key: "appraisals", label: t("Appraisals & Increments"),
      scope: t("Appraisals to approve, increments and promotions to decide, and approved increments to apply to the salary."),
      pending: waitingAppraisals, mine: waitingAppraisals, section: "appraisals" as const,
    }] : []),
    ...(canApproveOnboarding ? [{
      key: "onboarding", label: t("Onboarding approvals"), scope: t("New employees who sent in their onboarding details. Opens Review & Onboarding."),
      pending: null, mine: null, section: "overview" as const, open: () => router.push(ONBOARDING_APPROVALS_PATH),
    }] : []),
  ];
}
