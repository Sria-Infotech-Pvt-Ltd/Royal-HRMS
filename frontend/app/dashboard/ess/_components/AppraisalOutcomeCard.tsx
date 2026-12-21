"use client";

// "Published appraisal outcome": shown to the employee only once HR has published the appraisal (the API withholds the
// evaluation until then and never sends confidential remarks). Acknowledging means "I have read this", not "I agree";
// where the cycle allows it, the employee can record a disagreement with the acknowledgement.

import { useState } from "react";
import AppraisalCompensationCard from "@/components/performance/AppraisalCompensationCard";
import { Fact, FactGrid } from "@/components/performance/AppraisalFacts";
import { formatDate } from "@/lib/formatDate";
import { formatScore, ratingText } from "@/lib/performanceHub";
import { useT } from "@/hooks/useI18n";
import type { AppraisalReview } from "@/types/appraisal";

interface Props {
  review: AppraisalReview;
  isAcknowledging: boolean;
  onAcknowledge: (body: { comment: string; disagree: boolean; disagreement_remarks: string }) => void;
}

function Acknowledged({ review }: { review: AppraisalReview }) {
  const t = useT();
  return (
    <div className="pay-callout" style={{ marginTop: 12 }}>
      <b>{t("Acknowledged {date}", { date: formatDate(review.acknowledged_at) })}</b>
      <p>{review.acknowledgement_comment || t("No additional response")}</p>
      {review.disagreement_raised_at && <p>{t("Disagreement recorded: {remarks}", { remarks: review.disagreement_remarks })}</p>}
    </div>
  );
}

export default function AppraisalOutcomeCard({ review, isAcknowledging, onAcknowledge }: Props) {
  const t = useT();
  const [comment, setComment] = useState("");
  const [hasRead, setHasRead] = useState(false);
  const [disagrees, setDisagrees] = useState(false);
  const [remarks, setRemarks] = useState("");
  const canAcknowledge = !!review.allowed_actions.acknowledge;
  const isReady = hasRead && (!disagrees || !!remarks.trim());

  return (
    <div className="ess-card">
      <h2>{t("Published appraisal outcome")}</h2>
      <p>{t("Published {date}.", { date: formatDate(review.published_at) })}</p>
      <FactGrid>
        <Fact label={t("FINAL RATING")} value={ratingText(review.final_rating, review.rating_scale)} />
        <Fact label={t("FINAL SCORE")} value={formatScore(review.final_score)} />
        <Fact label={t("CATEGORY")} value={review.rating_category ? t(review.rating_category.label) : ""} />
        <Fact label={t("MANAGER RATING")} value={ratingText(review.manager_rating, review.rating_scale)} />
        <Fact label={t("MANAGER FEEDBACK")} value={review.manager_notes} />
        <Fact label={t("STRENGTHS")} value={review.manager_strengths} />
        <Fact label={t("IMPROVEMENT AREAS")} value={review.manager_improvement_areas} />
        <Fact label={t("TRAINING")} value={[review.manager_training_recommendation, review.hr_training_recommendation].filter(Boolean).join("\n")} />
        <Fact label={t("DEVELOPMENT PLAN")} value={review.manager_development_plan} />
        <Fact label={t("NEXT CHECK-IN")} value={review.manager_next_checkin ? formatDate(review.manager_next_checkin) : ""} />
        {review.promotion_decision === "approved" && <Fact label={t("PROMOTION")} value={t("Approved: {designation}", { designation: review.approved_designation })} />}
      </FactGrid>
      {review.compensation && <div style={{ marginTop: 12 }}><AppraisalCompensationCard figures={review.compensation} /></div>}

      {review.acknowledged_at ? <Acknowledged review={review} /> : canAcknowledge && (
        <>
          <div className="ess-form" style={{ marginTop: 14 }}>
            <div className="ess-field">
              <label htmlFor="appEmployeeComment">{t("MY RESPONSE (OPTIONAL)")}</label>
              <textarea id="appEmployeeComment" value={comment} maxLength={2000} onChange={event => setComment(event.target.value)} placeholder={t("Add a response or question for the review conversation")} />
            </div>
            {review.cycle_allow_disagreement && (
              <div className="ess-field">
                <label><input type="checkbox" checked={disagrees} onChange={event => setDisagrees(event.target.checked)} style={{ width: "auto", marginRight: 8 }} />{t("I DISAGREE WITH THIS APPRAISAL")}</label>
                {disagrees && <textarea aria-label={t("What do you disagree with?")} placeholder={t("What do you disagree with?")} value={remarks} maxLength={2000} onChange={event => setRemarks(event.target.value)} />}
              </div>
            )}
            <div className="ess-field">
              <label><input type="checkbox" checked={hasRead} onChange={event => setHasRead(event.target.checked)} style={{ width: "auto", marginRight: 8 }} />
                {t("I have read this appraisal. Acknowledgement does not mean I agree with every rating.")}</label>
            </div>
          </div>
          <div className="appraisal-actions">
            <button className="btn btn-filled" type="button" disabled={!isReady || isAcknowledging}
              onClick={() => onAcknowledge({ comment: comment.trim(), disagree: disagrees, disagreement_remarks: disagrees ? remarks.trim() : "" })}>
              {isAcknowledging ? t("Acknowledging…") : t("Acknowledge appraisal")}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
