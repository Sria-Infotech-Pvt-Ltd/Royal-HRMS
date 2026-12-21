"use client";

// One assigned goal on "My appraisal": the KRA / KPI as the manager or HR set it (target, measure, weightage, dates),
// then what the employee records against it: achievement, completion, status, self-rating, outcome, evidence reference
// and comments. Locked once the self-review is submitted.

import { useT } from "@/hooks/useI18n";
import type { GoalProgress } from "@/hooks/useMyAppraisal";
import { formatDate } from "@/lib/formatDate";
import { GOAL_STATUSES, ratingText } from "@/lib/performanceHub";
import { ratingOptions, type AppraisalGoal, type RatingScaleData } from "@/types/appraisal";

interface Props {
  goal: AppraisalGoal;
  value: GoalProgress;
  scale: RatingScaleData | null;
  disabled: boolean;
  onChange: (goalId: string, patch: Partial<GoalProgress>) => void;
}

export default function AppraisalGoalCard({ goal, value, scale, disabled, onChange }: Props) {
  const t = useT();
  const set = (patch: Partial<GoalProgress>) => onChange(goal.id, patch);
  const facts = [
    goal.target_metric && t("Target: {target}", { target: goal.target_metric }),
    goal.measurement_method && t("Measured by: {method}", { method: goal.measurement_method }),
    goal.due_date && t("Due {date}", { date: formatDate(goal.due_date) }),
  ].filter(Boolean);
  return (
    <div className="card mb-16" style={{ background: "var(--bg-low)" }}>
      <div style={{ padding: "16px 20px 4px" }}>
        {goal.kra_name && <small className="perf-muted">{goal.kra_name}</small>}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8 }}>
          <h4 style={{ fontSize: "0.95rem", margin: 0 }}>{goal.title}</h4>
          {goal.weight_percent !== null && (
            <span style={{ fontSize: 12, fontWeight: 600, color: "var(--on-variant)", whiteSpace: "nowrap" }}>{t("{percent}% weight", { percent: goal.weight_percent })}</span>
          )}
        </div>
        {goal.description && <p style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>{goal.description}</p>}
        {facts.length > 0 && <p style={{ fontSize: 12, color: "var(--on-variant)", margin: "4px 0 0" }}>{facts.join(" · ")}</p>}
      </div>

      <div className="ess-pair" style={{ padding: "8px 20px 20px", gap: 16 }}>
        <div className="field-group">
          <label className="field-label">{t("Actual achievement")}</label>
          <input className="field-input" disabled={disabled} maxLength={500} placeholder={t("e.g. 22% fewer incidents")} value={value.actual_achievement} onChange={event => set({ actual_achievement: event.target.value })} />
        </div>
        <div className="field-group">
          <label className="field-label">{t("Completion %")}</label>
          <input className="field-input" disabled={disabled} inputMode="numeric" value={value.completion_percent} onChange={event => set({ completion_percent: event.target.value.replace(/\D/g, "").slice(0, 3) })} />
        </div>
        <div className="field-group">
          <label className="field-label">{t("Status")}</label>
          <select className="field-input field-select" disabled={disabled} value={value.status} onChange={event => set({ status: GOAL_STATUSES.find(item => item.value === event.target.value)?.value ?? value.status })}>
            {GOAL_STATUSES.map(item => <option key={item.value} value={item.value}>{t(item.label)}</option>)}
          </select>
        </div>
        <div className="field-group">
          <label className="field-label">{t("Self rating")}</label>
          <select className="field-input field-select" disabled={disabled} value={value.self_rating} onChange={event => set({ self_rating: event.target.value })}>
            <option value="">{t("Choose rating")}</option>
            {ratingOptions(scale).map(option => <option key={option.value} value={option.value}>{ratingText(option.value, scale)}</option>)}
          </select>
        </div>
        <div className="field-group">
          <label className="field-label">{t("Evidence or link reference")}</label>
          <textarea className="field-input" rows={3} disabled={disabled} placeholder={t("Metric, project or document reference")} value={value.evidence_reference} onChange={event => set({ evidence_reference: event.target.value })} />
        </div>
        <div className="field-group">
          <label className="field-label">{t("My comments")}</label>
          <textarea className="field-input" rows={3} disabled={disabled} placeholder={t("What changed and why?")} value={value.self_comments} onChange={event => set({ self_comments: event.target.value })} />
        </div>
      </div>
      {goal.manager_rating && (
        <p className="perf-muted" style={{ padding: "0 20px 16px", margin: 0 }}>
          {t("Manager rating: {rating}", { rating: ratingText(goal.manager_rating, scale) })}{goal.manager_comments ? ` · ${goal.manager_comments}` : ""}
        </p>
      )}
    </div>
  );
}
