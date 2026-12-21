"use client";

// Growth — appraisal-open banner, a "Growth & feedback" page header with a
// real "Request feedback" action, goals for the active review cycle and a
// self/manager review timeline side by side, then a feedback-requests card.
// Split into GrowthAppraisalBanner / GrowthGoalsCard / GrowthReviewTimeline /
// FeedbackRequestsCard to keep this file under the project's line
// guideline.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import GrowthAppraisalBanner from "./GrowthAppraisalBanner";
import GrowthGoalsCard, { GrowthGoal } from "./GrowthGoalsCard";
import GrowthReviewTimeline from "./GrowthReviewTimeline";
import type { ActivityEntry } from "@/types/appraisal";
import FeedbackRequestModal from "./FeedbackRequestModal";
import FeedbackRequestsCard from "./FeedbackRequestsCard";
import { useT } from "@/hooks/useI18n";

interface ApiReview {
  cycle_name: string;
  status: string;
  status_display: string;
  cycle_self_review_due: string | null;
  cycle_manager_review_due: string | null;
  self_submitted_at: string | null;
  manager_submitted_at: string | null;
  activity_history: ActivityEntry[];
}

interface Props {
  onNavigateToAppraisals: () => void;
}

function cycleOpenedDate(review: ApiReview | null | undefined): string | null {
  // "added_to_cycle" is logged when HR launches the cycle; "Cycle opened" is the derived entry of appraisals from before the log.
  const opened = review?.activity_history?.find(entry => entry.action === "added_to_cycle" || entry.label === "Cycle opened");
  return opened?.at ?? null;
}

export default function GrowthTab({ onNavigateToAppraisals }: Props) {
  const t = useT();
  const { data: goals, loading, error } = useFetch<GrowthGoal[]>(API.performance.myGoals);
  const { data: review } = useFetch<ApiReview>(API.performance.myReview);
  const [showFeedbackModal, setShowFeedbackModal] = useState(false);
  const [feedbackKey, setFeedbackKey] = useState(0);

  const list = goals ?? [];
  // `review` is {} (not null) when there's no active cycle — see MyReviewView.
  // Checked by key count, not truthiness, so an empty object is never
  // mistaken for a real review (that's what rendered "undefined cycle
  // opened" below before this fix).
  const hasCycle = !!review && Object.keys(review).length > 0;
  const cycleName = hasCycle ? review!.cycle_name : null;

  return (
    <div>
      {hasCycle && (
        <GrowthAppraisalBanner cycleName={review!.cycle_name} onNavigateToAppraisals={onNavigateToAppraisals} />
      )}

      <div className="card mb-16">
        <div className="card-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
          <div className="card-title"><i className="ti ti-heart-handshake" /> {t("Growth & feedback")}</div>
          <button className="btn btn-ghost btn-sm" type="button" onClick={() => setShowFeedbackModal(true)}>
            {t("Request feedback")}
          </button>
        </div>
        <div style={{ padding: "0 20px 16px" }}>
          <p style={{ margin: 0, fontSize: 12.5, color: "var(--on-variant)" }}>
            {t("See your goals, review cycle and career conversations.")}
          </p>
        </div>
      </div>

      <FeedbackRequestsCard refreshKey={feedbackKey} />

      <div className="grid-2" style={{ alignItems: "stretch", marginBottom: 16 }}>
        <GrowthGoalsCard cycleName={cycleName} goals={list} loading={loading} error={error} onOpenAppraisal={onNavigateToAppraisals} />
        {hasCycle ? (
          <GrowthReviewTimeline
            input={{
              cycleName: review!.cycle_name,
              cycleOpenedAt: cycleOpenedDate(review),
              selfReviewDue: review!.cycle_self_review_due,
              managerReviewDue: review!.cycle_manager_review_due,
              selfSubmittedAt: review!.self_submitted_at,
              managerSubmittedAt: review!.manager_submitted_at,
            }}
          />
        ) : (
          <div className="card">
            <div className="card-header">
              <div className="card-title"><i className="ti ti-timeline" /> {t("Review timeline")}</div>
            </div>
            <div className="empty-state">
              <i className="ti ti-timeline" />
              <h3>{t("No active review cycle")}</h3>
              <p>{t("Your timeline will appear when HR opens a cycle.")}</p>
            </div>
          </div>
        )}
      </div>

      {showFeedbackModal && (
        <FeedbackRequestModal
          cycleName={cycleName}
          onClose={() => setShowFeedbackModal(false)}
          onSent={() => setFeedbackKey(k => k + 1)}
        />
      )}
    </div>
  );
}
