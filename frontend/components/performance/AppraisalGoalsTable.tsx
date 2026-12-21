"use client";

// The goals (KRA / KPI) of one appraisal: target, weightage, achievement, the employee's self-rating and, when the
// viewer may see it, the manager's goal-wise rating. `renderManagerCell` lets the manager's screen put an editable
// rating in that column; `renderActions` adds a last column (edit / remove) for whoever assigns goals.

import type { ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import { goalStatusLabel, ratingText } from "@/lib/performanceHub";
import type { AppraisalGoal, RatingScaleData } from "@/types/appraisal";

interface Props {
  goals: AppraisalGoal[];
  scale: RatingScaleData | null;
  showManager: boolean;
  renderManagerCell?: (goal: AppraisalGoal) => ReactNode;
  renderActions?: (goal: AppraisalGoal) => ReactNode;
}

function dates(goal: AppraisalGoal): string {
  const parts = [goal.start_date, goal.due_date].filter((value): value is string => !!value).map(value => formatDate(value));
  return parts.join(" – ");
}

export default function AppraisalGoalsTable({ goals, scale, showManager, renderManagerCell, renderActions }: Props) {
  const t = useT();
  if (goals.length === 0) return <p className="perf-muted">{t("No goals have been assigned for this cycle.")}</p>;
  const totalWeight = goals.reduce((sum, goal) => sum + (goal.weight_percent ?? 0), 0);
  return (
    <div className="table-wrap">
      <table className="perf-goals">
        <thead>
          <tr>
            <th>{t("KRA / KPI")}</th><th>{t("Weightage")}</th><th>{t("Achievement")}</th><th>{t("Self rating")}</th>
            {showManager && <th>{t("Manager rating")}</th>}
            {renderActions && <th>{t("Action")}</th>}
          </tr>
        </thead>
        <tbody>
          {goals.map(goal => (
            <tr key={goal.id}>
              <td>
                {goal.kra_name && <small className="perf-muted">{goal.kra_name}</small>}
                <strong>{goal.title}</strong>
                {goal.target_metric && <span className="perf-muted">{t("Target: {target}", { target: goal.target_metric })}</span>}
                {goal.measurement_method && <span className="perf-muted">{t("Measured by: {method}", { method: goal.measurement_method })}</span>}
                {dates(goal) && <span className="perf-muted">{dates(goal)}</span>}
              </td>
              <td>{goal.weight_percent === null ? "—" : `${goal.weight_percent}%`}</td>
              <td>
                <span>{goal.actual_achievement || "—"}</span>
                <span className="perf-muted">
                  {goal.completion_percent === null ? t(goalStatusLabel(goal.status)) : t("{percent}% · {status}", { percent: goal.completion_percent, status: t(goalStatusLabel(goal.status)) })}
                </span>
              </td>
              <td>
                {ratingText(goal.self_rating, scale) || "—"}
                {goal.self_comments && <span className="perf-muted">{goal.self_comments}</span>}
              </td>
              {showManager && (
                <td>
                  {renderManagerCell ? renderManagerCell(goal) : (
                    <>
                      {ratingText(goal.manager_rating, scale) || "—"}
                      {goal.manager_comments && <span className="perf-muted">{goal.manager_comments}</span>}
                    </>
                  )}
                </td>
              )}
              {renderActions && <td>{renderActions(goal)}</td>}
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className={totalWeight === 100 ? "" : "perf-weight-off"}>
            <td>{t("Total weightage")}</td>
            <td colSpan={showManager ? 4 : 3}>{totalWeight === 100 ? "100%" : t("{total}% (must total 100%)", { total: totalWeight })}</td>
            {renderActions && <td />}
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
