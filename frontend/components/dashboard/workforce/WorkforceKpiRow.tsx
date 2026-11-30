"use client";

// The five KPI cards across the top of the Workforce dashboard. Each value comes from a dashboard endpoint; a comparison is
// shown only where an earlier figure really exists (no made-up trends).

import { useRouter } from "next/navigation";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import { attendanceChangePoints, lastPeriodChange } from "@/lib/workforceDashboard";
import type { DashboardOverview } from "@/types/dashboard";
import KpiTile, { type KpiChange } from "./KpiTile";
import { WfxIcon } from "./WfxIcon";

interface Props { overview: DashboardOverview | null; overviewLoading: boolean; data: WorkforceDashboardData }

const signed = (value: number, unit: string) => `${value > 0 ? "+" : ""}${value}${unit}`;

export default function WorkforceKpiRow({ overview, overviewLoading, data }: Props) {
  const t = useT();
  const router = useRouter();
  const { headcountTrend, funnel, actionQueue } = data;

  const headcount = lastPeriodChange(headcountTrend.data?.series ?? []);
  const headcountChange: KpiChange | null = headcount.pct === null ? null : { text: signed(headcount.pct, "%"), isUp: headcount.isUp, isGood: headcount.isUp };

  const attendancePoints = overview ? attendanceChangePoints(overview.attendance_pct, overview.weekly_attendance, overview.total_headcount) : null;
  const attendanceChange: KpiChange | null = attendancePoints === null ? null : { text: signed(attendancePoints, " pp"), isUp: attendancePoints >= 0, isGood: attendancePoints >= 0 };

  const payrollPct = overview && overview.payroll_total > 0 ? Math.round((overview.payroll_ready / overview.payroll_total) * 100) : null;
  // Only the action queue counts all five kinds the tooltip names, so without it the card shows a dash, not another figure.
  const pending = actionQueue.data?.total_pending ?? 0;

  return (
    <div className="wfx-kpis wf-reveal" style={{ animationDelay: "0.05s" }}>
      <KpiTile
        label={t("Active employees")} value={String(overview?.total_headcount ?? 0)} icon={WfIcon.people} tone="brand"
        change={headcountChange} sub={headcountChange ? t("vs. last month") : t("{count} new this month", { count: overview?.new_this_month ?? 0 })}
        tooltip={t("Active employees today. The change compares this month's headcount with last month's.")}
        loading={overviewLoading} isUnavailable={!overview} onOpen={() => router.push("/dashboard/employees")}
      />
      <KpiTile
        label={t("Attendance today")} value={`${overview?.attendance_pct ?? 0}%`} icon={WfIcon.calendar} tone="ok"
        change={attendanceChange} sub={attendanceChange ? t("vs. the past week") : t("{count} present", { count: overview?.present_today ?? 0 })}
        tooltip={t("Employees marked present today, including anyone still punched in, as a share of headcount. Late arrivals and half days are shown in the attendance split. The change is against the average of the previous six days with attendance, in percentage points.")}
        loading={overviewLoading} isUnavailable={!overview} onOpen={() => router.push("/dashboard/attendance")}
      />
      <KpiTile
        label={t("Open positions")} value={String(funnel.data?.open_positions ?? 0)} icon={WfxIcon.briefcase} tone="warn"
        change={null} sub={t("{count} candidates interviewing", { count: funnel.data?.interview ?? 0 })}
        tooltip={t("Published job openings. Candidates interviewing are those with an interview scheduled or done.")}
        loading={funnel.loading} isUnavailable={funnel.data?.open_positions == null} onOpen={() => router.push("/dashboard/interview-list")}
      />
      <KpiTile
        label={t("Pending approvals")} value={String(pending)} icon={WfxIcon.clipboard} tone="info"
        change={null} sub={t("{count} leave requests", { count: actionQueue.data?.leave_approvals ?? 0 })}
        tooltip={t("Leave, attendance corrections, expenses, candidate reviews and onboarding submissions waiting on a decision.")}
        loading={actionQueue.loading} isUnavailable={!actionQueue.data} onOpen={() => router.push("/dashboard/approvals")}
      />
      <KpiTile
        label={t("Payroll data ready")} value={payrollPct === null ? "—" : `${payrollPct}%`} icon={WfxIcon.coins} tone="brand"
        change={null} sub={t("{count} records blocked", { count: overview?.payroll_blocked ?? 0 })}
        tooltip={t("Employees with an active salary, a salary structure and complete bank details, as a share of headcount. Payslips can be generated without bank details; they are needed for the salary transfer.")}
        loading={overviewLoading} isUnavailable={!overview} onOpen={() => router.push("/dashboard/payroll")}
      />
    </div>
  );
}
