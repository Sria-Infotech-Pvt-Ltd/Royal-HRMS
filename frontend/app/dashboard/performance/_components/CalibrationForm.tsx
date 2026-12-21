"use client";

// HR calibration: accept the manager's rating or adjust it with a reason, revise the increment / promotion / training
// recommendation, add internal remarks, and forward the appraisal for final approval. The manager's own ratings stay on
// the appraisal unchanged; HR's go into separate fields (backend calibrate_and_forward).

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { formatScore, ratingText } from "@/lib/performanceHub";
import { ratingOptions, type AppraisalReview } from "@/types/appraisal";

interface CalibrationValues {
  mode: "accept" | "adjust";
  final_rating: string;
  reason: string;
  hr_increment_percent: string;
  hr_increment_amount: string;
  hr_recommend_promotion: boolean;
  hr_proposed_designation: string;
  hr_training_recommendation: string;
  hr_internal_remarks: string;
}

interface Props {
  review: AppraisalReview;
  isBusy: boolean;
  onSubmit: (values: CalibrationValues) => void;
}

function initialValues(review: AppraisalReview): CalibrationValues {
  return {
    mode: "accept", final_rating: review.manager_rating, reason: "",
    hr_increment_percent: review.recommend_increment ? review.proposed_increment_percent ?? "" : "",
    hr_increment_amount: review.recommend_increment ? review.proposed_increment_amount ?? "" : "",
    hr_recommend_promotion: review.recommend_promotion, hr_proposed_designation: review.proposed_designation,
    hr_training_recommendation: review.manager_training_recommendation, hr_internal_remarks: "",
  };
}

export default function CalibrationForm({ review, isBusy, onSubmit }: Props) {
  const t = useT();
  const [values, setValues] = useState<CalibrationValues>(() => initialValues(review));
  const set = <Key extends keyof CalibrationValues>(key: Key, value: CalibrationValues[Key]) => setValues(previous => ({ ...previous, [key]: value }));
  const category = review.rating_category;
  const isSet = (value: string | number | null | undefined) => value !== null && value !== undefined && value !== "";
  const range = category && isSet(category.increment_min) && isSet(category.increment_max)
    ? t("Suggested increment for this category: {low}% to {high}%", { low: String(category.increment_min), high: String(category.increment_max) })
    : "";
  const isAdjusting = values.mode === "adjust";
  const isReady = isAdjusting ? !!values.final_rating && !!values.reason.trim() : !!review.manager_score;

  return (
    <div className="perf-form">
      <p className="perf-muted">
        {t("Manager rating {rating}, weighted score {score}.", { rating: ratingText(review.manager_rating, review.rating_scale) || "—", score: formatScore(review.manager_score) || "—" })}
        {category ? ` ${t("Category: {category}.", { category: t(category.label) })}` : ""} {range}
      </p>
      <div className="perf-choice" role="radiogroup" aria-label={t("Calibration")}>
        <label><input type="radio" checked={!isAdjusting} onChange={() => set("mode", "accept")} /> {t("Accept the manager rating")}</label>
        <label><input type="radio" checked={isAdjusting} onChange={() => set("mode", "adjust")} /> {t("Adjust the rating")}</label>
      </div>
      <div className="ess-form">
        {isAdjusting && (
          <div className="ess-field">
            <label htmlFor="calRating">{t("CALIBRATED RATING")}</label>
            <select id="calRating" value={values.final_rating} onChange={event => set("final_rating", event.target.value)}>
              <option value="">{t("Choose rating")}</option>
              {ratingOptions(review.rating_scale).map(option => <option key={option.value} value={option.value}>{ratingText(option.value, review.rating_scale)}</option>)}
            </select>
          </div>
        )}
        <div className="ess-field">
          <label htmlFor="calReason">{isAdjusting ? t("REASON FOR THE ADJUSTMENT") : t("CALIBRATION NOTE (OPTIONAL)")}</label>
          <textarea id="calReason" value={values.reason} maxLength={2000} onChange={event => set("reason", event.target.value)} />
        </div>
        <div className="ess-field">
          <label htmlFor="calPercent">{t("REVISED INCREMENT %")}</label>
          <input id="calPercent" inputMode="decimal" value={values.hr_increment_percent} onChange={event => set("hr_increment_percent", event.target.value)} />
        </div>
        <div className="ess-field">
          <label htmlFor="calAmount">{t("OR REVISED INCREMENT AMOUNT (₹ A YEAR)")}</label>
          <input id="calAmount" inputMode="decimal" value={values.hr_increment_amount} onChange={event => set("hr_increment_amount", event.target.value)} />
        </div>
        <div className="ess-field">
          <label><input type="checkbox" checked={values.hr_recommend_promotion} onChange={event => set("hr_recommend_promotion", event.target.checked)} style={{ width: "auto", marginRight: 8 }} />{t("RECOMMEND PROMOTION")}</label>
          {values.hr_recommend_promotion && (
            <input aria-label={t("Proposed designation")} placeholder={t("Proposed designation")} maxLength={100} value={values.hr_proposed_designation} onChange={event => set("hr_proposed_designation", event.target.value)} />
          )}
        </div>
        <div className="ess-field">
          <label htmlFor="calTraining">{t("TRAINING RECOMMENDATION")}</label>
          <textarea id="calTraining" value={values.hr_training_recommendation} maxLength={2000} onChange={event => set("hr_training_recommendation", event.target.value)} />
        </div>
        <div className="ess-field">
          <label htmlFor="calRemarks">{t("HR INTERNAL REMARKS (NOT SHOWN TO THE EMPLOYEE OR MANAGER)")}</label>
          <textarea id="calRemarks" value={values.hr_internal_remarks} maxLength={2000} onChange={event => set("hr_internal_remarks", event.target.value)} />
        </div>
      </div>
      <div className="appraisal-actions">
        <button type="button" className="btn btn-filled" disabled={isBusy || !isReady} onClick={() => onSubmit(values)}>
          {isBusy ? t("Working…") : review.cycle_requires_final_approval ? t("Save and forward for approval") : t("Save calibration")}
        </button>
      </div>
    </div>
  );
}

export type { CalibrationValues };
