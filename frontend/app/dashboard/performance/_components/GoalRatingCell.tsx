"use client";

// The manager's goal-wise rating and comment, saved on its own. The weighted score is worked out by the server from
// these ratings and the goal weightages, and shown back on the appraisal.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { ratingText } from "@/lib/performanceHub";
import { ratingOptions, type AppraisalGoal, type RatingScaleData } from "@/types/appraisal";

interface Props {
  goal: AppraisalGoal;
  scale: RatingScaleData | null;
  isBusy: boolean;
  onSave: (goalId: string, body: { manager_rating: string; manager_comments: string }) => void;
}

export default function GoalRatingCell({ goal, scale, isBusy, onSave }: Props) {
  const t = useT();
  const [rating, setRating] = useState(goal.manager_rating);
  const [comment, setComment] = useState(goal.manager_comments);
  const isChanged = rating !== goal.manager_rating || comment !== goal.manager_comments;
  return (
    <div className="perf-rating-cell">
      <select className="field-input field-select" aria-label={t("Manager rating for {goal}", { goal: goal.title })} value={rating} onChange={event => setRating(event.target.value)}>
        <option value="">{t("Choose rating")}</option>
        {ratingOptions(scale).map(option => <option key={option.value} value={option.value}>{ratingText(option.value, scale)}</option>)}
      </select>
      <input className="field-input" aria-label={t("Comment on {goal}", { goal: goal.title })} placeholder={t("Comment")} maxLength={2000} value={comment} onChange={event => setComment(event.target.value)} />
      {isChanged && (
        <button type="button" className="btn btn-outline btn-sm" disabled={isBusy || !rating} onClick={() => onSave(goal.id, { manager_rating: rating, manager_comments: comment.trim() })}>
          {isBusy ? t("Saving…") : t("Save rating")}
        </button>
      )}
    </div>
  );
}
