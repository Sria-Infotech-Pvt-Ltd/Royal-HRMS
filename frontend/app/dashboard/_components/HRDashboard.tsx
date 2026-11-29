"use client";

import { useT } from "@/hooks/useI18n";
import { useRouter } from "next/navigation";
import { OverviewItem, AttendanceTrend, AttendanceInsights, WfIcon } from "@/components/dashboard/WorkforceWidgets";
import WorkforceOperations from "@/components/dashboard/WorkforceOperations";
import DeptHeadcountChart from "@/components/dashboard/DeptHeadcountChart";
import LinkCard from "@/components/dashboard/LinkCard";
import { LeaveTrendCard, PayrollCostTrendCard } from "@/components/dashboard/TrendCharts";
import DashboardHero from "@/components/dashboard/workforce/DashboardHero";
import WorkforceKpiRow from "@/components/dashboard/workforce/WorkforceKpiRow";
import WorkforceTrendCard from "@/components/dashboard/workforce/WorkforceTrendCard";
import AttendanceDonutCard from "@/components/dashboard/workforce/AttendanceDonutCard";
import PriorityInboxCard from "@/components/dashboard/workforce/PriorityInboxCard";
import PayrollReadinessCard from "@/components/dashboard/workforce/PayrollReadinessCard";
import RecruitmentPipelineCard from "@/components/dashboard/workforce/RecruitmentPipelineCard";
import UpcomingEventsCard from "@/components/dashboard/workforce/UpcomingEventsCard";
import QuickActionsCard from "@/components/dashboard/workforce/QuickActionsCard";
import { buildApprovalsLink } from "@/lib/approvalLink";
import { useAfterMount } from "@/hooks/useAfterMount";
import { useDashboardOverview } from "@/hooks/useDashboardOverview";
import { usePermission } from "@/hooks/usePermission";
import { useWorkforceDashboard } from "@/hooks/useWorkforceDashboard";
import { useWorkforceExport } from "@/hooks/useWorkforceExport";
import type { SessionPayload } from "@/lib/session";

interface Props { session: SessionPayload }

// The viewer's clock, read after mount (the server's differs): module-level so useAfterMount gets a stable function.
const readNow = (): Date | null => new Date();

/**
 * The Workforce dashboard (superusers and HR, see app/dashboard/page.tsx): a banner, five KPI cards, the trend, attendance,
 * priority, payroll, recruitment, events and quick-action widgets, then the analytics, the weekly attendance, the lifecycle
 * register and the platform safeguards that were here before. Every figure comes from a dashboard endpoint.
 */
export default function HRDashboard({ session }: Props) {
  const router = useRouter();
  const t = useT();
  const { data: overview, loading } = useDashboardOverview();
  const widgets = useWorkforceDashboard();
  // Same gate as the Employee Directory's export button: Payroll Admin and HR hold it, a Reporting Manager does not.
  const canExport = usePermission("employees.export");
  const { isExporting, exportReport } = useWorkforceExport();

  const now = useAfterMount(readNow, null);
  const hour = now?.getHours() ?? 12;
  const firstName = (session?.name ?? "").trim().split(/\s+/)[0];
  const greeting = !now || !firstName ? "" : hour < 12 ? t("Good morning, {name}. ", { name: firstName }) : hour < 17 ? t("Good afternoon, {name}. ", { name: firstName }) : t("Good evening, {name}. ", { name: firstName });
  const dateLabel = now?.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" }) ?? "";
  const monthLabel = new Date().toLocaleDateString("en-IN", { month: "long", year: "numeric" });
  const totalHeadcount = overview?.total_headcount ?? 0;

  function reviewPriorities() {
    const inbox = document.getElementById("wfx-priority-inbox");
    inbox?.scrollIntoView({ behavior: "smooth", block: "center" });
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

      <section className="wf-reveal" style={{ animationDelay: "0.16s" }} aria-labelledby="wf-analytics-title">
        <header className="wf-analytics-head">
          <h2 id="wf-analytics-title">{t("Analytics")}</h2>
          <p>{t("Where people work, and how leave and payroll cost have moved over the last six months.")}</p>
        </header>
        <div className="wfx-analytics-grid">
          <LinkCard href="/dashboard/employees" label={t("Open employees")}><DeptHeadcountChart /></LinkCard>
          <LinkCard href={buildApprovalsLink({ type: "leave", status: "all" })} label={t("Open leave requests")}><LeaveTrendCard /></LinkCard>
          <LinkCard href="/dashboard/payroll" label={t("Open payroll")}><PayrollCostTrendCard /></LinkCard>
        </div>
      </section>

      <div className="wf-modules">
        <LinkCard href="/dashboard/attendance" label={t("Open attendance")}>
          <section className="wf-card wf-reveal" style={{ animationDelay: "0.18s" }}>
            <header className="wf-card-head">
              <div>
                <h2>{t("Attendance this week")}</h2>
                <p>{t("Employees present each day, as a share of total headcount.")}</p>
              </div>
            </header>
            <div className="wf-week">
              <AttendanceTrend data={overview?.weekly_attendance ?? []} total={totalHeadcount} loading={loading} />
              <AttendanceInsights data={overview?.weekly_attendance ?? []} total={totalHeadcount} loading={loading} />
            </div>
          </section>
        </LinkCard>

        <section className="wf-card wf-reveal" style={{ animationDelay: "0.2s" }}>
          <header className="wf-card-head">
            <div>
              <h2>{t("Dashboard overview")}</h2>
              <p>{t("Current records and items requiring attention.")}</p>
            </div>
          </header>
          <div className="wf-ov-list">
            <OverviewItem
              icon={WfIcon.userPlus} tone="brand" label={t("Onboarding")} loading={loading}
              sub={t("{count} joining this week", { count: overview?.joining_this_week ?? 0 })}
              chip={t("{count} in progress", { count: overview?.onboarding_in_progress ?? 0 })} chipTone="warn"
              onOpen={() => router.push("/dashboard/candidate-review")}
            />
            <OverviewItem
              icon={WfIcon.wallet} tone="info" label={t("Payroll readiness")} loading={loading} sub={monthLabel}
              chip={t("{ready} of {total} ready", { ready: overview?.payroll_ready ?? 0, total: overview?.payroll_total ?? 0 })}
              chipTone={(overview?.payroll_blocked ?? 0) > 0 ? "warn" : "ok"}
              onOpen={() => router.push("/dashboard/payroll")}
            />
            <OverviewItem
              icon={WfIcon.shield} tone="crit" label={t("Compliance")} loading={loading} sub={t("Statutory declarations")}
              chip={t("{percent}% complete", { percent: overview?.compliance_pct ?? 0 })} chipTone={(overview?.compliance_pct ?? 0) >= 90 ? "ok" : "warn"}
              progress={overview?.compliance_pct ?? 0}
              onOpen={() => router.push("/dashboard/reports")}
            />
          </div>
        </section>
      </div>

      <WorkforceOperations overview={overview} overviewLoading={loading} />
    </div>
  );
}
