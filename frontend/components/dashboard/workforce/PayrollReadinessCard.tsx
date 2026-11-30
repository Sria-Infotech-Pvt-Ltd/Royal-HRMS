"use client";

// Where the latest payroll cycle stands: Employee data → Attendance → Processing → Final review → Release, from the cycle's
// status, plus the share of employees ready for payroll. Only people who hold payroll.view are sent the cycle (the endpoint
// refuses everyone else); the readiness share comes from the overview, which they can see.

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import type { ReactNode } from "react";
import { payrollSteps, type StepState } from "@/lib/workforceDashboard";
import type { DashboardOverview } from "@/types/dashboard";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import { WfxIcon } from "./WfxIcon";
import WidgetState from "./WidgetState";

interface Props { overview: DashboardOverview | null; overviewLoading: boolean; data: WorkforceDashboardData }

// What the circle of each step shows: a tick when done, "!" when it needs attention, nothing otherwise.
const STEP_MARK: Record<StepState, ReactNode> = { done: WfIcon.check, attention: "!", current: null, pending: null };

export default function PayrollReadinessCard({ overview, overviewLoading, data }: Props) {
  const t = useT();
  const { payroll } = data;
  const cycle = payroll.data;
  const readyPct = overview && overview.payroll_total > 0 ? Math.round((overview.payroll_ready / overview.payroll_total) * 100) : null;
  const steps = payrollSteps(cycle?.cycle_status ?? "", overview?.payroll_blocked ?? 0);
  const stateText = { done: t("Completed"), attention: t("Needs attention"), current: t("In progress"), pending: t("Pending") };
  // Without payroll.view there is no request (status stays null and data null): show the readiness share only.
  const canSeeCycle = cycle !== null || payroll.loading || payroll.error !== null;

  return (
    <section className="wf-card wfx-card" aria-labelledby="wfx-payroll-title">
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfxIcon.layers}</span>
        <div>
          <h2 id="wfx-payroll-title">{t("Payroll readiness")}</h2>
          <p>{cycle?.cycle_label && cycle.cycle_label !== "No cycle yet" ? cycle.cycle_label : t("No payroll cycle yet")}</p>
        </div>
        {readyPct !== null && <span className="wfx-badge">{t("{pct}% ready", { pct: readyPct })}</span>}
      </header>
      <WidgetState
        loading={overviewLoading || payroll.loading} status={payroll.status} error={payroll.error}
        isEmpty={!overview} emptyText={t("Payroll readiness is not available.")} onRetry={payroll.refetch}
      >
        {canSeeCycle ? (
          <ol className="wfx-steps">
            {steps.map(step => (
              <li key={step.label} className={step.state}>
                <span className="wfx-step-dot" aria-hidden="true">{STEP_MARK[step.state]}</span>
                <b>{step.label}</b>
                <small>{stateText[step.state]}</small>
              </li>
            ))}
          </ol>
        ) : (
          <p className="wfx-state wfx-muted">{t("{count} records blocked", { count: overview?.payroll_blocked ?? 0 })}</p>
        )}
        <p className="wfx-foot">
          {overview && overview.payroll_blocked > 0
            ? t("{count} employees need salary or bank details before payroll", { count: overview.payroll_blocked })
            : t("Every employee is ready for payroll")}
          <Link href="/dashboard/payroll" className="wf-link">{t("Open payroll")}</Link>
        </p>
      </WidgetState>
    </section>
  );
}
