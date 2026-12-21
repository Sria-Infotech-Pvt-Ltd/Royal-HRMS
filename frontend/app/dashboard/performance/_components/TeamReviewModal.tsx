"use client";

// One team member's appraisal, from the reviewer's side: assign the KRA / KPI goals while the self-review is open, then
// read the submitted self-review, rate each goal, write the evaluation and recommendations, and send it to HR (or
// return it to the employee). The API allows this only to the employee's reviewer (or HR) and only at the right stage.

import { useState } from "react";
import Modal from "@/components/Modal";
import { confirmDialog } from "@/components/DialogProvider";
import { Section, StatusBadge } from "@/components/performance/AppraisalFacts";
import AppraisalGoalsTable from "@/components/performance/AppraisalGoalsTable";
import AppraisalHistoryPanel from "@/components/performance/AppraisalHistoryPanel";
import { CalibrationReadout, ManagerEvaluationReadout, SelfAssessmentReadout } from "@/components/performance/AppraisalReadout";
import { useAppraisalReview } from "@/hooks/useAppraisalReview";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { formatDate } from "@/lib/formatDate";
import type { AppraisalGoal } from "@/types/appraisal";
import GoalAssignForm from "./GoalAssignForm";
import GoalRatingCell from "./GoalRatingCell";
import ManagerAssessmentForm from "./ManagerAssessmentForm";

interface Props {
  reviewId: string;
  onClose: () => void;
  onChanged: () => void;
}

export default function TeamReviewModal({ reviewId, onClose, onChanged }: Props) {
  const t = useT();
  const loaded = useAppraisalReview(reviewId);
  const [editingGoal, setEditingGoal] = useState<AppraisalGoal | "new" | null>(null);
  const send: typeof loaded.send = async (...args) => {
    const isDone = await loaded.send(...args);
    if (isDone) onChanged();
    return isDone;
  };
  const state = { ...loaded, send };
  const review = loaded.review;
  const can = review?.allowed_actions ?? {};

  const saveGoal = async (body: object) => {
    if (!review) return;
    const url = editingGoal && editingGoal !== "new" ? API.performance.reviewGoalDetail(review.id, editingGoal.id) : API.performance.reviewGoals(review.id);
    if (await send("goal", editingGoal && editingGoal !== "new" ? "patch" : "post", url, body)) setEditingGoal(null);
  };
  const removeGoal = async (goal: AppraisalGoal) => {
    if (review && await confirmDialog(t("Remove the goal \"{goal}\" from this appraisal?", { goal: goal.title }))) {
      await send("goal", "delete", API.performance.reviewGoalDetail(review.id, goal.id));
    }
  };

  return (
    <Modal
      title={<h2 className="modal-title">{t("Appraisal")} <em style={{ color: "var(--brand-ink)" }}>{t("review")}</em></h2>}
      onClose={onClose} size="lg" closeDisabled={loaded.busy !== ""} scrollBody
      footer={<button className="btn btn-ghost" type="button" onClick={onClose} disabled={loaded.busy !== ""}>{t("Close")}</button>}
    >
      {!review ? (
        loaded.isLoading ? <p className="perf-muted">{t("Loading…")}</p> : <div className="alert alert-error">{loaded.loadError || t("This appraisal could not be opened.")}</div>
      ) : (
        <div className="perf-stack">
          <div className="ess-pagehead">
            <div>
              <h2>{review.employee_name}</h2>
              <p>{[review.cycle_name, review.employee_code, review.employee_designation].filter(Boolean).join(" · ")}</p>
            </div>
            <StatusBadge status={review.status} isOverdue={review.is_overdue} />
          </div>
          {loaded.error && <div className="alert alert-error" role="alert">{loaded.error}</div>}
          {review.status === "returned" && <div className="pay-callout"><b>{t("Returned for changes")}</b><p>{review.return_reason}</p></div>}
          {can.manager_review && review.manager_return_reason && <div className="pay-callout"><b>{t("HR returned this for correction")}</b><p>{review.manager_return_reason}</p></div>}
          {!review.self_submitted_at && (
            <p className="hint">{t("Waiting for the employee to submit their self-review. Self-review due {date}.", { date: review.cycle_self_review_due ? formatDate(review.cycle_self_review_due) : "—" })}</p>
          )}

          <Section title={t("Goals (KRA / KPI)")} icon="ti-target-arrow"
            note={can.assign_goals ? t("Assign the goals for this cycle. Their weightage must total 100% before the employee can submit.") : undefined}
            aside={can.assign_goals && editingGoal === null ? <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingGoal("new")}><i className="ti ti-plus" /> {t("Add goal")}</button> : null}>
            {editingGoal !== null && <GoalAssignForm goal={editingGoal === "new" ? null : editingGoal} isBusy={loaded.busy === "goal"} onCancel={() => setEditingGoal(null)} onSave={saveGoal} />}
            <AppraisalGoalsTable goals={review.goals} scale={review.rating_scale} showManager={!!review.self_submitted_at}
              renderManagerCell={can.manager_review ? goal => <GoalRatingCell goal={goal} scale={review.rating_scale} isBusy={loaded.busy === "rating"} onSave={(goalId, body) => send("rating", "patch", API.performance.reviewGoalDetail(review.id, goalId), body)} /> : undefined}
              renderActions={can.assign_goals ? goal => (
                <span className="perf-badges">
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingGoal(goal)}>{t("Edit")}</button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => removeGoal(goal)} disabled={loaded.busy !== ""}>{t("Remove")}</button>
                </span>
              ) : undefined} />
          </Section>

          {review.self_submitted_at && <SelfAssessmentReadout review={review} />}
          {can.manager_review ? (
            <Section title={t("Your assessment")} icon="ti-user-check" note={t("Assess the submitted evidence, rate each goal above, and propose a development plan.")}>
              <ManagerAssessmentForm review={review} state={state} />
            </Section>
          ) : <ManagerEvaluationReadout review={review} />}
          <CalibrationReadout review={review} />
          <AppraisalHistoryPanel review={review} />
        </div>
      )}
    </Modal>
  );
}
