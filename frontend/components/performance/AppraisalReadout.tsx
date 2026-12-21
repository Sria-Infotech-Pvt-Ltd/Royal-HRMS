"use client";

// Read-only views of what each party recorded on an appraisal, kept separate so nobody's ratings overwrite another's:
// the employee's self-assessment, the manager's evaluation and recommendations, HR's calibration and the final
// approval. Fields the viewer may not see arrive blank from the API and show as "—".

import { useT } from "@/hooks/useI18n";
import { formatDate, formatDateTime } from "@/lib/formatDate";
import { formatPayAmount } from "@/lib/formatMoney";
import { formatScore, ratingText } from "@/lib/performanceHub";
import type { AppraisalReview } from "@/types/appraisal";
import { Fact, FactGrid, Section } from "./AppraisalFacts";

interface Props { review: AppraisalReview }

function incrementText(percent: string | null, amount: string | null): string {
  if (percent) return `${formatScore(percent)}%`;
  return amount ? formatPayAmount(amount) : "";
}

export function SelfAssessmentReadout({ review }: Props) {
  const t = useT();
  const submitted = review.self_submitted_at ? t("Submitted {date}.", { date: formatDateTime(review.self_submitted_at) }) : t("Not submitted yet.");
  return (
    <Section title={t("Self-assessment")} icon="ti-user-edit" note={submitted}>
      <FactGrid>
        <Fact label={t("SELF RATING")} value={ratingText(review.self_rating, review.rating_scale)} />
        <Fact label={t("SELF SCORE")} value={formatScore(review.self_score)} />
        <Fact label={t("KEY ACHIEVEMENTS")} value={review.key_achievements} />
        <Fact label={t("WHAT CHANGED")} value={review.what_changed} />
        <Fact label={t("STRENGTHS")} value={review.key_strengths} />
        <Fact label={t("DEVELOPMENT AREAS")} value={review.development_areas} />
        <Fact label={t("SUPPORT NEEDED")} value={review.support_needed} />
        <Fact label={t("NEXT CYCLE GOAL")} value={review.next_cycle_goal} />
        <Fact label={t("EMPLOYEE COMMENTS")} value={review.employee_comments} />
        <Fact label={t("METRIC REFERENCE")} value={review.metric_reference} />
      </FactGrid>
    </Section>
  );
}

export function ManagerEvaluationReadout({ review }: Props) {
  const t = useT();
  if (!review.manager_submitted_at && !review.manager_rating) return null;
  const promotion = review.recommend_promotion ? t("Yes: {designation}", { designation: review.proposed_designation }) : t("No");
  return (
    <Section title={t("Manager evaluation")} icon="ti-user-check"
      note={review.manager_submitted_at ? t("Submitted {date} by {name}.", { date: formatDateTime(review.manager_submitted_at), name: review.manager_name }) : t("Draft, not submitted yet.")}>
      <FactGrid>
        <Fact label={t("MANAGER RATING")} value={ratingText(review.manager_rating, review.rating_scale)} />
        <Fact label={t("WEIGHTED SCORE")} value={formatScore(review.manager_score)} />
        <Fact label={t("PERFORMANCE FEEDBACK")} value={review.manager_notes} />
        <Fact label={t("STRENGTHS")} value={review.manager_strengths} />
        <Fact label={t("IMPROVEMENT AREAS")} value={review.manager_improvement_areas} />
        <Fact label={t("TRAINING RECOMMENDATION")} value={review.manager_training_recommendation} />
        <Fact label={t("DEVELOPMENT PLAN")} value={review.manager_development_plan} />
        <Fact label={t("NEXT CHECK-IN")} value={review.manager_next_checkin ? formatDate(review.manager_next_checkin) : ""} />
        <Fact label={t("RECOMMENDED INCREMENT")} value={review.recommend_increment ? incrementText(review.proposed_increment_percent, review.proposed_increment_amount) : t("No")} />
        <Fact label={t("RECOMMENDED PROMOTION")} value={promotion} />
        <Fact label={t("PIP RECOMMENDED")} value={review.recommend_pip ? t("Yes") : t("No")} />
        <Fact label={t("CONFIDENTIAL REMARKS")} value={review.manager_remarks} />
      </FactGrid>
      {review.manager_return_reason && (
        <div className="pay-callout"><b>{t("Returned by HR")}</b><p>{review.manager_return_reason}</p></div>
      )}
    </Section>
  );
}

export function CalibrationReadout({ review }: Props) {
  const t = useT();
  if (!review.hr_calibrated_at) return null;
  const category = review.rating_category ? t(review.rating_category.label) : "";
  return (
    <Section title={t("HR calibration")} icon="ti-scale" note={t("Calibrated {date} by {name}.", { date: formatDateTime(review.hr_calibrated_at), name: review.calibrated_by_name })}>
      <FactGrid>
        <Fact label={t("FINAL RATING")} value={ratingText(review.final_rating, review.rating_scale)} />
        <Fact label={t("FINAL SCORE")} value={formatScore(review.final_score)} />
        <Fact label={t("CATEGORY")} value={category} />
        <Fact label={t("CALIBRATION NOTE")} value={review.calibration_note} />
        <Fact label={t("REVISED INCREMENT")} value={incrementText(review.hr_increment_percent, review.hr_increment_amount)} />
        <Fact label={t("PROMOTION")} value={review.hr_recommend_promotion ? t("Yes: {designation}", { designation: review.hr_proposed_designation }) : ""} />
        <Fact label={t("TRAINING")} value={review.hr_training_recommendation} />
        <Fact label={t("HR INTERNAL REMARKS")} value={review.hr_internal_remarks} />
      </FactGrid>
    </Section>
  );
}

const DECISION_TEXT = { "": "Pending", approved: "Approved", rejected: "Rejected" } as const;

export function ApprovalReadout({ review }: Props) {
  const t = useT();
  if (!review.approved_at && !review.increment_decision && !review.promotion_decision) return null;
  const increment = review.increment_decision === "approved"
    ? t("Approved: {increment} from {date}", { increment: incrementText(review.approved_increment_percent, review.approved_increment_amount), date: formatDate(review.increment_effective_date) })
    : t(DECISION_TEXT[review.increment_decision]);
  return (
    <Section title={t("Final approval")} icon="ti-gavel"
      note={review.approved_at ? t("Approved {date} by {name}.", { date: formatDateTime(review.approved_at), name: review.approved_by_name || t("company policy (no approval step)") }) : t("Waiting for approval.")}>
      <FactGrid>
        <Fact label={t("APPROVAL REMARKS")} value={review.approval_remarks} />
        <Fact label={t("INCREMENT")} value={review.pending_decisions.includes("increment") || review.increment_decision ? increment : ""} />
        <Fact label={t("PROMOTION")} value={review.promotion_decision === "approved" ? t("Approved: {designation}", { designation: review.approved_designation }) : review.pending_decisions.includes("promotion") || review.promotion_decision ? t(DECISION_TEXT[review.promotion_decision]) : ""} />
      </FactGrid>
    </Section>
  );
}
