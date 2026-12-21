"use client";

// The dedicated Manager dashboard (/dashboard/team). Managers also have the employee-style workspace at /dashboard/ess;
// this is a separate screen. Every figure comes from the existing manager endpoint (the manager's own direct reports) and
// each approval workflow's own scoped list; a figure with no source is a dash. Tiles, rows and shortcuts open the screen
// behind them, and only when the route guard (proxy.ts, via lib/routeAccess) would let this manager in; the pages' own
// guards and APIs still decide access.
import { useEffect, useState } from "react";
import HrQuickActionsCard, { type HrQuickAction } from "@/components/dashboard/hrhome/HrQuickActionsCard";
import { HrHomeBanner, StatTiles, type StatTile } from "@/components/dashboard/hrhome/HrHomeHeader";
import {
  PendingTeamApprovalsCard, RecentTeamActivityCard, TeamOverviewCard, TeamRequestsMonthCard,
} from "@/components/dashboard/managerhome/ManagerHomeCards";
import styles from "@/components/dashboard/hrhome/hrHome.module.css";
import { useManagerHomeData } from "@/hooks/useManagerHomeData";
import { useRouteLink } from "@/hooks/useRouteLink";
import { buildApprovalsLink } from "@/lib/approvalLink";
import { HR_HOME_LINKS } from "@/lib/hrHome";
import { monthKey, pendingFor, teamApprovalRows, totalTeamPending } from "@/lib/managerHome";
import type { ApprovalKind } from "@/app/dashboard/approvals/_data";
import type { SessionPayload } from "@/lib/session";
import { useT } from "@/hooks/useI18n";

export default function ManagerHomeDashboard({ session }: { session: SessionPayload }) {
  const t = useT();
  // Reads the server-provided session, not the client-side permission hook, so the server HTML and the first browser
  // render agree on what is a link (the hook is empty during SSR and caused a hydration mismatch here before).
  const openRoute = useRouteLink(session);
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => setNow(new Date()), []);
  const data = useManagerHomeData(now);

  const openApprovals = openRoute(HR_HOME_LINKS.approvals);
  const openTeam = openRoute(HR_HOME_LINKS.employees);
  // A workflow tile opens Team Approvals on that workflow's pending requests.
  const openPending = (kind: ApprovalKind) => openRoute(buildApprovalsLink({ type: kind, status: "pending" }));

  const rows = teamApprovalRows(data.team);
  const tiles: StatTile[] = [
    { key: "members", label: t("Team Members"), icon: "ti-users", value: data.breakdown.total, onOpen: openTeam },
    {
      key: "pending", label: t("Pending Approvals"), icon: "ti-file-text", value: data.team.length > 0 ? totalTeamPending(rows) : null,
      onOpen: openRoute(HR_HOME_LINKS.pendingApprovals),
    },
    { key: "leave", label: t("Leave Requests"), icon: "ti-calendar-event", value: pendingFor(data.team, "leave"), onOpen: openPending("leave") },
    { key: "wfh", label: t("WFH Requests"), icon: "ti-home-2", value: pendingFor(data.team, "wfh"), onOpen: openPending("wfh") },
    { key: "expense", label: t("Expense Requests"), icon: "ti-wallet", value: pendingFor(data.team, "expense"), onOpen: openPending("expense") },
    {
      key: "correction", label: t("Attendance Regularization"), icon: "ti-clock-edit", value: pendingFor(data.team, "attendance_correction"),
      onOpen: openPending("attendance_correction"),
    },
  ];
  // A shortcut is listed only when its page opens for this manager (the guard would otherwise send them straight back).
  const shortcut = (key: string, label: string, icon: string, href: string): HrQuickAction | null => {
    const open = openRoute(href);
    return open ? { key, label, icon, onClick: open } : null;
  };
  const actions: HrQuickAction[] = [
    shortcut("approve", t("Approve Requests"), "ti-circle-check", HR_HOME_LINKS.approvals),
    shortcut("attendance", t("Team Attendance"), "ti-calendar-check", HR_HOME_LINKS.attendance),
    shortcut("reports", t("Team Reports"), "ti-chart-bar", "/dashboard/reports"),
    shortcut("team", t("View Team"), "ti-users", HR_HOME_LINKS.employees),
  ].filter((action): action is HrQuickAction => action !== null);

  return (
    <div className={styles.page}>
      <HrHomeBanner title={t("Manager Dashboard")} name={session.name} designation={session.designation} now={now} onOpenWorkspace={openRoute("/dashboard/ess")} />
      <StatTiles tiles={tiles} isLoading={data.isLoading} />
      {data.error && <p role="alert" style={{ color: "var(--error)", margin: 0 }}>{data.error}</p>}
      <div className={styles.grid3}>
        <TeamOverviewCard breakdown={data.breakdown} isLoading={data.isLoading} onOpenTeam={openTeam ?? null} openRoute={openRoute} />
        <PendingTeamApprovalsCard rows={rows} isLoading={data.isLoading} onOpen={openApprovals} openRoute={openRoute} />
        <HrQuickActionsCard actions={actions} />
        <RecentTeamActivityCard activity={data.activity} now={now} isLoading={data.isLoading} />
        <TeamRequestsMonthCard counts={data.waitingThisMonth} kinds={data.team.map(count => count.kind)} month={monthKey(now)} openRoute={openRoute} />
      </div>
    </div>
  );
}
