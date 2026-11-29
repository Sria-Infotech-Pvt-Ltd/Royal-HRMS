"use client";

// Candidates in each hiring stage: Applications → Screening → Interview → Offer → Hired, from the HR recruitment funnel.
// Applications counts every candidate (rejected included); each later stage counts the candidates currently in it.
// The funnel is company-wide with no filters on the backend, so none are offered here.

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import { pipelineStages } from "@/lib/workforceDashboard";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import WidgetState from "./WidgetState";

export default function RecruitmentPipelineCard({ data }: { data: WorkforceDashboardData }) {
  const t = useT();
  const { funnel } = data;
  const stages = pipelineStages(funnel.data);

  return (
    <section className="wf-card wfx-card" aria-labelledby="wfx-pipe-title">
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfIcon.userPlus}</span>
        <div>
          <h2 id="wfx-pipe-title">{t("Recruitment pipeline")}</h2>
          <p>{t("{count} open positions", { count: funnel.data?.open_positions ?? 0 })}</p>
        </div>
        <Link href="/dashboard/interview-list" className="wf-link">{t("Open recruitment")}</Link>
      </header>
      <WidgetState
        loading={funnel.loading} status={funnel.status} error={funnel.error}
        isEmpty={!funnel.data} emptyText={t("No candidates yet.")} onRetry={funnel.refetch}
      >
        <ol className="wfx-funnel" aria-label={t("Recruitment pipeline")}>
          {stages.map((stage, index) => (
            <li key={stage.key} style={{ ["--step" as string]: index }}>
              <b>{stage.count}</b>
              <span>{stage.label}</span>
            </li>
          ))}
        </ol>
      </WidgetState>
    </section>
  );
}
