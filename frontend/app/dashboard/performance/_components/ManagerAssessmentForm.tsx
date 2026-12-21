"use client";

// The reviewer's evaluation: overall rating, feedback, strengths, improvement areas, training, development plan, next
// check-in, confidential remarks, and the increment / promotion / PIP recommendations. Saving keeps a draft; sending
// goes to HR calibration. The weighted score shown is the server's, recalculated on every save.

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import ReasonAction from "@/components/performance/ReasonAction";
import { useT } from "@/hooks/useI18n";
import type { AppraisalReviewState } from "@/hooks/useAppraisalReview";
import { API } from "@/lib/api/endpoints";
import { formatScore, ratingText } from "@/lib/performanceHub";
import { ratingOptions, type AppraisalReview } from "@/types/appraisal";

interface ManagerValues {
  manager_rating: string; manager_notes: string; manager_strengths: string; manager_improvement_areas: string;
  manager_training_recommendation: string; manager_development_plan: string; manager_next_checkin: string; manager_remarks: string;
  recommend_increment: boolean; increment_basis: "percent" | "amount"; increment_figure: string;
  recommend_promotion: boolean; proposed_designation: string; recommend_pip: boolean;
}

type TextKey = "manager_notes" | "manager_strengths" | "manager_improvement_areas" | "manager_training_recommendation" | "manager_development_plan" | "manager_remarks";

function fromReview(review: AppraisalReview): ManagerValues {
  return {
    manager_rating: review.manager_rating, manager_notes: review.manager_notes, manager_strengths: review.manager_strengths,
    manager_improvement_areas: review.manager_improvement_areas, manager_training_recommendation: review.manager_training_recommendation,
    manager_development_plan: review.manager_development_plan, manager_next_checkin: review.manager_next_checkin ?? "", manager_remarks: review.manager_remarks,
    recommend_increment: review.recommend_increment, increment_basis: review.proposed_increment_amount && !review.proposed_increment_percent ? "amount" : "percent",
    increment_figure: review.proposed_increment_percent ? formatScore(review.proposed_increment_percent) : review.proposed_increment_amount ?? "",
    recommend_promotion: review.recommend_promotion, proposed_designation: review.proposed_designation, recommend_pip: review.recommend_pip,
  };
}

function toBody(values: ManagerValues): object {
  const { increment_basis: basis, increment_figure: figure, ...rest } = values;
  const hasFigure = values.recommend_increment && figure.trim() !== "";
  return {
    ...rest, manager_next_checkin: values.manager_next_checkin || null,
    proposed_increment_percent: hasFigure && basis === "percent" ? figure.trim() : null,
    proposed_increment_amount: hasFigure && basis === "amount" ? figure.trim() : null,
    proposed_designation: values.recommend_promotion ? values.proposed_designation.trim() : "",
  };
}

function Recommendations({ values, set }: { values: ManagerValues; set: <Key extends keyof ManagerValues>(key: Key, value: ManagerValues[Key]) => void }) {
  const t = useT();
  return (
    <div className="ess-form">
      <div className="ess-field">
        <label><input type="checkbox" checked={values.recommend_increment} onChange={event => set("recommend_increment", event.target.checked)} style={{ width: "auto", marginRight: 8 }} />{t("RECOMMEND AN INCREMENT")}</label>
        {values.recommend_increment && (
          <div className="perf-inline">
            <select aria-label={t("Increment as")} value={values.increment_basis} onChange={event => set("increment_basis", event.target.value === "amount" ? "amount" : "percent")}>
              <option value="percent">%</option><option value="amount">{t("₹ a year")}</option>
            </select>
            <input aria-label={t("Proposed increment")} inputMode="decimal" value={values.increment_figure} onChange={event => set("increment_figure", event.target.value)} />
          </div>
        )}
      </div>
      <div className="ess-field">
        <label><input type="checkbox" checked={values.recommend_promotion} onChange={event => set("recommend_promotion", event.target.checked)} style={{ width: "auto", marginRight: 8 }} />{t("RECOMMEND A PROMOTION")}</label>
        {values.recommend_promotion && <input aria-label={t("Proposed designation")} placeholder={t("Proposed designation")} maxLength={100} value={values.proposed_designation} onChange={event => set("proposed_designation", event.target.value)} />}
      </div>
      <div className="ess-field">
        <label><input type="checkbox" checked={values.recommend_pip} onChange={event => set("recommend_pip", event.target.checked)} style={{ width: "auto", marginRight: 8 }} />{t("RECOMMEND A PERFORMANCE IMPROVEMENT PLAN")}</label>
      </div>
    </div>
  );
}

export default function ManagerAssessmentForm({ review, state }: { review: AppraisalReview; state: AppraisalReviewState }) {
  const t = useT();
  const [values, setValues] = useState<ManagerValues>(() => fromReview(review));
  const set = <Key extends keyof ManagerValues>(key: Key, value: ManagerValues[Key]) => setValues(previous => ({ ...previous, [key]: value }));
  const isBusy = state.busy !== "";
  const saveDraft = () => state.send("save", "patch", API.performance.reviewDetail(review.id), toBody(values));
  const sendToHr = async () => {
    if (await saveDraft()) await state.send("submit", "post", API.performance.submitManagerReview(review.id));
  };
  const texts: { key: TextKey; label: string }[] = [
    { key: "manager_notes", label: t("PERFORMANCE FEEDBACK") },
    { key: "manager_strengths", label: t("STRENGTHS") },
    { key: "manager_improvement_areas", label: t("IMPROVEMENT AREAS") },
    { key: "manager_training_recommendation", label: t("TRAINING RECOMMENDATION") },
    { key: "manager_development_plan", label: t("DEVELOPMENT PLAN") },
    { key: "manager_remarks", label: t("CONFIDENTIAL REMARKS (HR AND APPROVERS ONLY)") },
  ];

  return (
    <div className="perf-form">
      <p className="perf-muted">{t("Weighted score so far: {score}", { score: formatScore(review.manager_score) || t("rate every goal to calculate it") })}</p>
      <div className="ess-form">
        <div className="ess-field">
          <label htmlFor="mgrRating">{t("OVERALL RATING")}</label>
          <select id="mgrRating" value={values.manager_rating} onChange={event => set("manager_rating", event.target.value)}>
            <option value="">{t("Choose rating")}</option>
            {ratingOptions(review.rating_scale).map(option => <option key={option.value} value={option.value}>{ratingText(option.value, review.rating_scale)}</option>)}
          </select>
        </div>
        <div className="ess-field">
          <label htmlFor="mgrCheckin">{t("NEXT CHECK-IN")}</label>
          <DateInput id="mgrCheckin" value={values.manager_next_checkin} onChange={isoDate => set("manager_next_checkin", isoDate)} />
        </div>
        {texts.map(item => (
          <div key={item.key} className="ess-field">
            <label htmlFor={`mgr-${item.key}`}>{item.label}</label>
            <textarea id={`mgr-${item.key}`} value={values[item.key]} maxLength={4000} onChange={event => set(item.key, event.target.value)} />
          </div>
        ))}
      </div>
      <Recommendations values={values} set={set} />
      <div className="appraisal-actions">
        <button type="button" className="btn btn-ghost" onClick={saveDraft} disabled={isBusy}>{state.busy === "save" ? t("Saving…") : t("Save draft")}</button>
        <button type="button" className="btn btn-filled" onClick={sendToHr} disabled={isBusy}>{state.busy === "submit" ? t("Working…") : t("Send to HR calibration")}</button>
        {review.allowed_actions.return_to_employee && (
          <ReasonAction label={t("Return to employee")} icon="ti-arrow-back-up" prompt={t("What should the employee correct?")} confirmLabel={t("Return to employee")}
            isBusy={state.busy === "return"} onSubmit={reason => state.send("return", "post", API.performance.returnReview(review.id), { reason })} />
        )}
      </div>
    </div>
  );
}
