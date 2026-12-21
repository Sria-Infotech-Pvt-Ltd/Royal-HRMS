"use client";

// The "<Cycle> goals" card on Growth: the KRA / KPI goals assigned to the employee for the cycle, with weightage, target
// date, status and progress. Goals are assigned by the manager or HR (not created by the employee); progress, achievement
// and self-ratings are recorded on the Appraisals tab.

import { formatDate } from "@/lib/formatDate";
import { goalStatusLabel } from "@/lib/performanceHub";
import { useT } from "@/hooks/useI18n";
import type { AppraisalGoal } from "@/types/appraisal";

export type GrowthGoal = Pick<AppraisalGoal, "id" | "kra_name" | "title" | "description" | "target_metric" | "due_date" | "status" | "weight_percent" | "completion_percent">;

const STATUS_BADGE: Record<string, string> = {
  not_started: "badge-neutral", on_track: "badge-success", at_risk: "badge-warn", completed: "badge-info", not_achieved: "badge-error",
};

interface Props {
  cycleName: string | null;
  goals: GrowthGoal[];
  loading: boolean;
  error: string | null;
  onOpenAppraisal: () => void;
}

function GoalRow({ goal }: { goal: GrowthGoal }) {
  const t = useT();
  const details = [
    goal.kra_name,
    goal.target_metric || goal.description,
    goal.weight_percent === null ? "" : t("{percent}% weight", { percent: goal.weight_percent }),
    t("Due {date}", { date: goal.due_date ? formatDate(goal.due_date) : "—" }),
  ].filter(Boolean);
  return (
    <div style={{ padding: "14px 0", borderBottom: "1px solid var(--outline-v)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      <div style={{ minWidth: 0 }}>
        <div style={{ fontWeight: 600 }}>{goal.title}</div>
        <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{details.join(" · ")}</div>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        {goal.completion_percent !== null && <span className="perf-muted">{t("{percent}% done", { percent: goal.completion_percent })}</span>}
        <span className={`badge ${STATUS_BADGE[goal.status] ?? "badge-neutral"}`}>{t(goalStatusLabel(goal.status))}</span>
      </div>
    </div>
  );
}

export default function GrowthGoalsCard({ cycleName, goals, loading, error, onOpenAppraisal }: Props) {
  const t = useT();
  return (
    <div className="card mb-16">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-target-arrow" /> {cycleName ? t("{cycle} goals", { cycle: cycleName }) : t("Goals")}</div>
      </div>
      <div style={{ padding: "4px 20px 0" }}>
        <p style={{ margin: 0, fontSize: 12.5, color: "var(--on-variant)" }}>
          {cycleName ? t("Your manager or HR assigns your goals. Record your progress on the Appraisals tab.") : t("No review cycle is open right now.")}
        </p>
      </div>
      <div style={{ padding: "8px 20px 16px" }}>
        {error && <div className="alert alert-error mb-16">{error}</div>}
        {loading ? (
          <div className="empty-state"><i className="ti ti-loader-2 spin" /><h3>{t("Loading…")}</h3></div>
        ) : goals.length === 0 ? (
          <div className="empty-state">
            <i className="ti ti-target-arrow" />
            <h3>{t("No goals yet")}</h3>
            <p>{cycleName ? t("Your manager or HR has not assigned goals for this cycle yet.") : t("Goals appear here once HR launches a review cycle.")}</p>
          </div>
        ) : (
          goals.map(goal => <GoalRow key={goal.id} goal={goal} />)
        )}
        {cycleName && goals.length > 0 && (
          <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 12 }} onClick={onOpenAppraisal}><i className="ti ti-edit" /> {t("Update progress")}</button>
        )}
      </div>
    </div>
  );
}
