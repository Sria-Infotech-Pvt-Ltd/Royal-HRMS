"use client";

import { useT } from "@/hooks/useI18n";
import DashboardHero from "@/components/dashboard/workforce/DashboardHero";
import WorkforceKpiRow from "@/components/dashboard/workforce/WorkforceKpiRow";
import WorkforceTrendCard from "@/components/dashboard/workforce/WorkforceTrendCard";
import AttendanceDonutCard from "@/components/dashboard/workforce/AttendanceDonutCard";
import PriorityInboxCard from "@/components/dashboard/workforce/PriorityInboxCard";
import PayrollReadinessCard from "@/components/dashboard/workforce/PayrollReadinessCard";
import RecruitmentPipelineCard from "@/components/dashboard/workforce/RecruitmentPipelineCard";
import UpcomingEventsCard from "@/components/dashboard/workforce/UpcomingEventsCard";
import QuickActionsCard from "@/components/dashboard/workforce/QuickActionsCard";
import WorkforceEarlierSections from "@/components/dashboard/workforce/WorkforceEarlierSections";
import { useAfterMount } from "@/hooks/useAfterMount";
import { useDashboardOverview } from "@/hooks/useDashboardOverview";
import { usePermission } from "@/hooks/usePermission";
import { useWorkforceDashboard } from "@/hooks/useWorkforceDashboard";
import { useWorkforceExport } from "@/hooks/useWorkforceExport";
import type { SessionPayload } from "@/lib/session";
import { formatDate } from "@/lib/formatDate";

interface Props { session: SessionPayload }

// The viewer's clock, read after mount (the server's differs): module-level so useAfterMount gets a stable function.
const readNow = (): Date | null => new Date();

/**
 * The Workforce dashboard (superusers and HR, see app/dashboard/page.tsx): a banner, five KPI cards, the trend, attendance,
 * priority, payroll, recruitment, events and quick-action widgets, then the analytics, the weekly attendance, the lifecycle
 * register and the platform safeguards that were here before. Every figure comes from a dashboard endpoint.
 */
export default function HRDashboard({ session }: Props) {
  const t = useT();
  const { data: overview, loading } = useDashboardOverview();
  const widgets = useWorkforceDashboard();
  // Same gate as the Employee Directory's export button: Payroll Admin and HR hold it, a Reporting Manager does not.
  const canExport = usePermission("employees.export");
  const { isExporting, exportReport } = useWorkforceExport();

  const now = useAfterMount(readNow, null);
  const hour = now?.getHours() ?? 12;
  const firstName = (session?.name ?? "").trim().split(/\s+/)[0];
  let greeting = "";
  if (now && firstName) {
    if (hour < 12) greeting = t("Good morning, {name}. ", { name: firstName });
    else if (hour < 17) greeting = t("Good afternoon, {name}. ", { name: firstName });
    else greeting = t("Good evening, {name}. ", { name: firstName });
  }
  const dateLabel = (now ? `${now.toLocaleDateString("en-GB", { weekday: "long" })}, ${formatDate(now)}` : "");
  const monthLabel = now?.toLocaleDateString("en-IN", { month: "long", year: "numeric" }) ?? "";

  function reviewPriorities() {
    const inbox = document.getElementById("wfx-priority-inbox");
    const isReducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    inbox?.scrollIntoView({ behavior: isReducedMotion ? "auto" : "smooth", block: "center" });
    inbox?.focus({ preventScroll: true });
  }

  return (
    <div className="wf-dashboard wf-compact">
      <DashboardHero
        dateLabel={dateLabel} greeting={greeting} canExport={canExport} isExporting={isExporting}
        onReviewPriorities={reviewPriorities} onExport={exportReport}
      />
      <WorkforceKpiRow overview={overview} overviewLoading={loading} data={widgets} />

      <div className="wfx-grid wfx-row-3 wf-reveal" style={{ animationDelay: "0.08s" }}>
        <WorkforceTrendCard data={widgets} />
        <AttendanceDonutCard data={widgets} />
        <PriorityInboxCard overview={overview} overviewLoading={loading} data={widgets} />
      </div>
      <div className="wfx-grid wfx-row-2 wf-reveal" style={{ animationDelay: "0.1s" }}>
        <PayrollReadinessCard overview={overview} overviewLoading={loading} data={widgets} />
        <RecruitmentPipelineCard data={widgets} />
      </div>
      <div className="wfx-grid wfx-row-2b wf-reveal" style={{ animationDelay: "0.12s" }}>
        <UpcomingEventsCard data={widgets} />
        <QuickActionsCard canExport={canExport} isExporting={isExporting} onExport={exportReport} />
      </div>

      <WorkforceEarlierSections overview={overview} loading={loading} monthLabel={monthLabel} />
    </div>
  );
}
