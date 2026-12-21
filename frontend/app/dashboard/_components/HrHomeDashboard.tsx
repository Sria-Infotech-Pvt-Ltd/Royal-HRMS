"use client";

// The dedicated HR dashboard (/dashboard/hr). HR users also have the employee-style workspace at /dashboard/ess; this
// is a separate screen. Every figure comes from existing authorized APIs (see hooks/useHrHomeData); a figure with no
// source is a dash. Tiles, rows and shortcuts open the screen behind them, and only when the route guard (proxy.ts, via
// lib/routeAccess) would let this person in; the pages' own guards and APIs still decide access.
import { useEffect, useState } from "react";
import HrQuickActionsCard, { type HrQuickAction } from "@/components/dashboard/hrhome/HrQuickActionsCard";
import { HrHomeBanner, HrHomeTiles } from "@/components/dashboard/hrhome/HrHomeHeader";
import {
  HrPendingRequestsCard, HrPipelineCard, HrRecentActivitiesCard, HrTeamComplianceCard,
} from "@/components/dashboard/hrhome/HrHomeCards";
import styles from "@/components/dashboard/hrhome/hrHome.module.css";
import { useHrHomeData } from "@/hooks/useHrHomeData";
import { usePermission } from "@/hooks/usePermission";
import { useRouteLink } from "@/hooks/useRouteLink";
import { HR_HOME_LINKS } from "@/lib/hrHome";
import type { SessionPayload } from "@/lib/session";
import { useT } from "@/hooks/useI18n";

export default function HrHomeDashboard({ session }: { session: SessionPayload }) {
  const t = useT();
  const openRoute = useRouteLink(session);
  const data = useHrHomeData();
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => setNow(new Date()), []);

  // The two actions that also need the right to do the thing, not just to open the page.
  const canHire = usePermission("employees.create");
  const canAddCandidate = usePermission("recruitment.create");

  // A shortcut is listed only when its page opens for this person (the guard would otherwise send them straight back).
  const shortcut = (key: string, label: string, icon: string, href: string, isAllowed = true): HrQuickAction | null => {
    const open = isAllowed ? openRoute(href) : undefined;
    return open ? { key, label, icon, onClick: open } : null;
  };
  const actions: HrQuickAction[] = [
    shortcut("interviews", t("Interview List"), "ti-list-details", HR_HOME_LINKS.recruitment),
    shortcut("hire", t("Register Employee"), "ti-user-plus", "/dashboard/employees?action=hire", canHire),
    shortcut("approve", t("Approve Requests"), "ti-circle-check", HR_HOME_LINKS.approvals),
    shortcut("candidate", t("Add Candidate"), "ti-user-search", "/dashboard/interview-list?action=add", canAddCandidate),
    shortcut("onboarding", t("Assign Onboarding"), "ti-clipboard-check", HR_HOME_LINKS.onboarding),
    shortcut("reports", t("Generate Reports"), "ti-chart-bar", "/dashboard/reports"),
  ].filter((action): action is HrQuickAction => action !== null);

  return (
    <div className={styles.page}>
      <HrHomeBanner name={session.name} designation={session.designation} now={now} onOpenWorkspace={openRoute("/dashboard/ess")} />
      <HrHomeTiles
        overview={data.overview} pipeline={data.pipeline} isLoading={data.isOverviewLoading || data.isApprovalsLoading}
        pendingApprovals={data.pendingRows.length > 0 ? data.pendingApprovals : null} openRoute={openRoute}
      />
      <div className={styles.grid3}>
        <HrPendingRequestsCard rows={data.pendingRows} isLoading={data.isApprovalsLoading} onOpen={openRoute(HR_HOME_LINKS.approvals)} openRoute={openRoute} />
        <HrPipelineCard pipeline={data.pipeline} onOpen={openRoute(HR_HOME_LINKS.recruitment)} />
        <HrQuickActionsCard actions={actions} />
        <HrRecentActivitiesCard activities={data.activities} now={now} isLoading={data.isActivitiesLoading} openRoute={openRoute} />
        <HrTeamComplianceCard attendanceExceptions={data.overview?.attendance_exceptions_today ?? null} onOpenAttendance={openRoute(HR_HOME_LINKS.attendance)} />
      </div>
    </div>
  );
}
