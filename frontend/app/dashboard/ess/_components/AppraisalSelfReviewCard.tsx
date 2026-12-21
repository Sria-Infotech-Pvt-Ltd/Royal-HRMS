"use client";

// The editable self-review: one card per assigned goal, then the cycle-wide reflection and overall self-rating. Save
// keeps a draft; Submit locks it and notifies the reviewer (the server refuses it if goals are missing, their weightage
// does not total 100%, or a rating is missing).

import { useEffect, useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import { useT } from "@/hooks/useI18n";
import { goalProgress, type GoalProgress, type MyAppraisalState, type SelfReflection } from "@/hooks/useMyAppraisal";
import type { AppraisalReview } from "@/types/appraisal";
import AppraisalGoalCard from "./AppraisalGoalCard";
import AppraisalReflectionFields from "./AppraisalReflectionFields";

interface Props {
  review: AppraisalReview;
  state: MyAppraisalState;
}

const reflectionOf = (review: AppraisalReview): SelfReflection => ({
  key_achievements: review.key_achievements, key_strengths: review.key_strengths, development_areas: review.development_areas,
  support_needed: review.support_needed, next_cycle_goal: review.next_cycle_goal, employee_comments: review.employee_comments,
  self_rating: review.self_rating,
});

export default function AppraisalSelfReviewCard({ review, state }: Props) {
  const t = useT();
  const [reflection, setReflection] = useState<SelfReflection>(() => reflectionOf(review));
  const [goalForms, setGoalForms] = useState<Record<string, GoalProgress>>({});
  const [isConfirming, setIsConfirming] = useState(false);
  const isEditable = !!review.allowed_actions.edit_self_review;

  // Goals can be added or changed by the reviewer while the self-review is open: keep what was typed, add new ones.
  useEffect(() => {
    setGoalForms(previous => Object.fromEntries(review.goals.map(goal => [goal.id, previous[goal.id] ?? goalProgress(goal)])));
  }, [review.goals]);

  const setGoal = (goalId: string, patch: Partial<GoalProgress>) => {
    const goal = review.goals.find(item => item.id === goalId);
    if (goal) setGoalForms(previous => ({ ...previous, [goalId]: { ...(previous[goalId] ?? goalProgress(goal)), ...patch } }));
  };
  const submit = async () => {
    setIsConfirming(false);
    await state.submit(reflection, goalForms);
  };

  return (
    <div className="card mb-16">
      <div className="card-header"><div className="card-title"><i className="ti ti-file-text" /> {t("Self-review")}</div></div>
      <div style={{ padding: "16px 20px 4px" }}>
        <p style={{ fontSize: 12, color: "var(--on-variant)", margin: 0 }}>
          {isEditable ? t("Record outcomes against each goal, with evidence that your reviewer can verify.") : t("Your self-review has been submitted and can no longer be edited.")}
        </p>
      </div>
      <div style={{ padding: "12px 20px 20px" }}>
        {review.goals.length === 0 ? (
          <p style={{ fontSize: 13, color: "var(--on-variant)" }}>
            {review.goals_required ? t("No goals have been assigned to you for this cycle yet. Your manager or HR assigns them.") : t("This appraisal is on the overall rating; no goals are needed.")}
          </p>
        ) : review.goals.map(goal => (
          <AppraisalGoalCard key={goal.id} goal={goal} value={goalForms[goal.id] ?? goalProgress(goal)} scale={review.rating_scale} disabled={!isEditable} onChange={setGoal} />
        ))}
        <AppraisalReflectionFields value={reflection} scale={review.rating_scale} disabled={!isEditable} onChange={(field, value) => setReflection(previous => ({ ...previous, [field]: value }))} />
        {isEditable && (
          <div style={{ display: "flex", gap: 10, marginTop: 8 }}>
            <button className="btn btn-ghost" onClick={() => state.saveDraft(reflection, goalForms)} disabled={state.busy !== ""}>{state.busy === "save" ? t("Saving…") : t("Save draft")}</button>
            <button className="btn btn-filled" onClick={() => setIsConfirming(true)} disabled={state.busy !== ""}>{state.busy === "submit" ? t("Submitting…") : t("Submit self-review")}</button>
          </div>
        )}
      </div>
      {isConfirming && (
        <ConfirmModal
          title={t("Submit self-review?")}
          body={t("Once submitted, your self-review answers and ratings are locked and can no longer be edited. Your manager will be notified to complete their review.")}
          confirmLabel={t("Submit Self-Review")} danger saving={state.busy === "submit"} onConfirm={submit} onCancel={() => setIsConfirming(false)}
        />
      )}
    </div>
  );
}
