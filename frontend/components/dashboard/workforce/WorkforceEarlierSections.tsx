"use client";

// The sections that were on the Workforce dashboard before its redesign, kept below the new widgets: analytics (department
// headcount, leave and payroll-cost trends), this week's attendance, the dashboard overview list, the lifecycle action register
// and the platform safeguards.

import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { OverviewItem, AttendanceTrend, AttendanceInsights, WfIcon } from "@/components/dashboard/WorkforceWidgets";
import WorkforceOperations from "@/components/dashboard/WorkforceOperations";
import DeptHeadcountChart from "@/components/dashboard/DeptHeadcountChart";
import LinkCard from "@/components/dashboard/LinkCard";
import { LeaveTrendCard, PayrollCostTrendCard } from "@/components/dashboard/TrendCharts";
import { buildApprovalsLink } from "@/lib/approvalLink";
import type { DashboardOverview } from "@/types/dashboard";

interface Props {
  overview: DashboardOverview | null;
  loading: boolean;
  /** e.g. "November 2026", read on the viewer's clock after mount ("" before). */
  monthLabel: string;
}

export default function WorkforceEarlierSections({ overview, loading, monthLabel }: Props) {
  const t = useT();
  const router = useRouter();
  const totalHeadcount = overview?.total_headcount ?? 0;
  // Net pay totals need payroll.view (the endpoint refuses without it), so the chart is not shown without it.
  const canViewPayroll = usePermission("payroll.view");
  return (
    <>
        <section className="wf-reveal" style={{ animationDelay: "0.16s" }} aria-labelledby="wf-analytics-title">
          <header className="wf-analytics-head">
            <h2 id="wf-analytics-title">{t("Analytics")}</h2>
            <p>{t("Where people work, and how leave and payroll cost have moved over the last six months.")}</p>
          </header>
          <div className="wfx-analytics-grid">
            <LinkCard href="/dashboard/employees" label={t("Open employees")}><DeptHeadcountChart /></LinkCard>
            <LinkCard href={buildApprovalsLink({ type: "leave", status: "all" })} label={t("Open leave requests")}><LeaveTrendCard /></LinkCard>
            {canViewPayroll && <LinkCard href="/dashboard/payroll" label={t("Open payroll")}><PayrollCostTrendCard /></LinkCard>}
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
    </>
  );
}
