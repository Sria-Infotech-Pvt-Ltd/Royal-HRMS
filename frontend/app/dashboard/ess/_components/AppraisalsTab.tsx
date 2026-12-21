"use client";

// Appraisals: "My appraisal". The assigned goals with the employee's progress and self-rating, the cycle-wide
// reflection, evidence files, the stage tracker and activity history, and, once HR publishes it, the outcome to
// acknowledge. Everything shown comes from the server's view for the employee (no confidential remarks; the
// evaluation only after publication).

import { useT } from "@/hooks/useI18n";
import { useMyAppraisal } from "@/hooks/useMyAppraisal";
import { stageMeta } from "@/lib/performanceHub";
import AppraisalSelfReviewCard from "./AppraisalSelfReviewCard";
import AppraisalEvidenceCard from "./AppraisalEvidenceCard";
import AppraisalStageTracker from "./AppraisalStageTracker";
import AppraisalActivityHistory from "./AppraisalActivityHistory";
import AppraisalOutcomeCard from "./AppraisalOutcomeCard";

export default function AppraisalsTab() {
  const t = useT();
  const state = useMyAppraisal();
  const { review } = state;

  if (state.isLoading) {
    return <div className="empty-state"><i className="ti ti-loader-2 spin" /><h3>{t("Loading…")}</h3></div>;
  }
  if (state.loadError) return <div className="alert alert-error">{state.loadError}</div>;
  if (!review) {
    return (
      <div>
        <h2 style={{ margin: "0 0 16px", fontSize: "1.3rem" }}>{t("My appraisal")}</h2>
        <div className="empty-state">
          <i className="ti ti-file-text" />
          <h3>{t("No active review cycle")}</h3>
          <p>{t("Your appraisal form will appear here once HR launches a review cycle.")}</p>
        </div>
      </div>
    );
  }

  const isCancelled = review.status === "cancelled";
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.3rem" }}>{t("My appraisal")}</h2>
          <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--on-variant)" }}>
            {[review.cycle_name, review.employee_name, review.manager_name ? t("Reviewer: {name}", { name: review.manager_name }) : ""].filter(Boolean).join(" · ")}
          </p>
        </div>
        <span style={{ color: "var(--primary)", fontWeight: 600, fontSize: 13, whiteSpace: "nowrap" }}>{t(stageMeta(review.status).label)}</span>
      </div>

      {state.notice && <div className={`alert ${state.notice.kind === "error" ? "alert-error" : "alert-success"} mb-16`} role="status">{state.notice.text}</div>}
      {isCancelled && <div className="alert alert-error mb-16">{t("This appraisal was cancelled by HR.")}</div>}
      {review.status === "returned" && (
        <div className="pay-callout mb-16"><b>{t("Returned for changes")}</b><p>{review.return_reason || t("Please revise your self-review.")}</p></div>
      )}
      {review.allowed_actions.acknowledge && (
        <div className="alert alert-info mb-16">{t("Your appraisal outcome has been published. Review it below and acknowledge it.")}</div>
      )}

      <div className="ess-split-wide">
        <div style={{ minWidth: 0 }}>
          {review.published_at && (
            <div className="mb-16">
              <AppraisalOutcomeCard review={review} isAcknowledging={state.busy === "acknowledge"} onAcknowledge={state.acknowledge} />
            </div>
          )}
          {!isCancelled && <AppraisalSelfReviewCard review={review} state={state} />}
          <AppraisalEvidenceCard review={review} state={state} />
        </div>
        <div style={{ minWidth: 0 }}>
          <AppraisalStageTracker
            input={{
              selfSubmittedAt: review.self_submitted_at, managerSubmittedAt: review.manager_submitted_at,
              hrCalibratedAt: review.hr_calibrated_at, approvedAt: review.approved_at, requiresApproval: review.cycle_requires_final_approval,
              publishedAt: review.published_at, acknowledgedAt: review.acknowledged_at,
              selfReviewDue: review.cycle_self_review_due, managerReviewDue: review.cycle_manager_review_due,
            }}
          />
          <AppraisalActivityHistory entries={review.activity_history ?? []} />
        </div>
      </div>
    </div>
  );
}
