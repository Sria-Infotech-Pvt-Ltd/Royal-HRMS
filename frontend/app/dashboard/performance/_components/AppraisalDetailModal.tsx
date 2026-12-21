"use client";

// One appraisal as HR or an approver works on it: who it is, where it stands, every party's input kept separately,
// the salary figures for an approved increment, the record around it, and the steps the user can take now.

import Modal from "@/components/Modal";
import AppraisalCompensationCard from "@/components/performance/AppraisalCompensationCard";
import { Fact, FactGrid, Section, StatusBadge } from "@/components/performance/AppraisalFacts";
import AppraisalGoalsTable from "@/components/performance/AppraisalGoalsTable";
import AppraisalHistoryPanel from "@/components/performance/AppraisalHistoryPanel";
import { ApprovalReadout, CalibrationReadout, ManagerEvaluationReadout, SelfAssessmentReadout } from "@/components/performance/AppraisalReadout";
import { useAppraisalReview } from "@/hooks/useAppraisalReview";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { formatDate } from "@/lib/formatDate";
import { cycleTypeLabel } from "@/lib/performanceHub";
import type { AppraisalReview } from "@/types/appraisal";
import { ApproverActionPanel, HrActionPanel } from "./ReviewActionPanels";

interface Props {
  reviewId: string;
  onClose: () => void;
  /** Called after any step succeeds, so the queue behind the dialog can refresh its counts. */
  onChanged: () => void;
}

function Summary({ review }: { review: AppraisalReview }) {
  const t = useT();
  return (
    <FactGrid>
      <Fact label={t("EMPLOYEE")} value={`${review.employee_name} · ${review.employee_code}`} />
      <Fact label={t("DEPARTMENT / DESIGNATION")} value={[review.employee_department, review.employee_designation].filter(Boolean).join(" · ")} />
      <Fact label={t("BRANCH")} value={review.employee_branch} />
      <Fact label={t("REVIEWER")} value={review.manager_name || t("Not assigned")} />
      <Fact label={t("CYCLE")} value={`${review.cycle_name} · ${t(cycleTypeLabel(review.cycle_type))}`} />
      <Fact label={t("TEMPLATE")} value={review.template_name} />
      <Fact label={t("SELF-REVIEW DUE")} value={review.cycle_self_review_due ? formatDate(review.cycle_self_review_due) : ""} />
      <Fact label={t("MANAGER REVIEW DUE")} value={review.cycle_manager_review_due ? formatDate(review.cycle_manager_review_due) : ""} />
    </FactGrid>
  );
}

function Notices({ review }: { review: AppraisalReview }) {
  const t = useT();
  return (
    <>
      {review.status === "cancelled" && <div className="alert alert-error">{t("Cancelled: {reason}", { reason: review.cancel_reason || "—" })}</div>}
      {review.pending_decisions.length > 0 && (
        <div className="alert alert-info">{t("Waiting for a decision on: {items}. It can be published once every recommendation is decided.", { items: review.pending_decisions.map(item => (item === "increment" ? t("increment") : t("promotion"))).join(", ") })}</div>
      )}
      {review.disagreement_raised_at && (
        <div className="pay-callout"><b>{t("The employee disagrees with this appraisal")}</b><p>{review.disagreement_remarks}</p></div>
      )}
    </>
  );
}

export default function AppraisalDetailModal({ reviewId, onClose, onChanged }: Props) {
  const t = useT();
  const state = useAppraisalReview(reviewId);
  const { review } = state;
  const send: typeof state.send = async (...args) => {
    const isDone = await state.send(...args);
    if (isDone) onChanged();
    return isDone;
  };
  const actions = { ...state, send };

  return (
    <Modal
      title={<h2 className="modal-title">{t("Appraisal")} <em style={{ color: "var(--brand-ink)" }}>{review ? review.employee_name : ""}</em></h2>}
      onClose={onClose} size="lg" closeDisabled={state.busy !== ""} scrollBody
      footer={<button className="btn btn-ghost" type="button" onClick={onClose} disabled={state.busy !== ""}>{t("Close")}</button>}
    >
      {state.isLoading ? (
        <p className="perf-muted">{t("Loading…")}</p>
      ) : !review ? (
        <div className="alert alert-error">{state.loadError || t("This appraisal could not be opened.")}</div>
      ) : (
        <div className="perf-stack">
          <div className="perf-detail-head">
            <StatusBadge status={review.status} isOverdue={review.is_overdue} />
            <span className="perf-muted">{review.status_display}</span>
          </div>
          {state.error && <div className="alert alert-error" role="alert">{state.error}</div>}
          <Notices review={review} />
          <Summary review={review} />
          <HrActionPanel review={review} state={actions} />
          <ApproverActionPanel review={review} state={actions} />
          {review.compensation && (
            <AppraisalCompensationCard figures={review.compensation} canApply={!!review.allowed_actions.apply_increment} isApplying={state.busy === "apply"}
              onApply={() => send("apply", "post", API.performance.applyIncrement(review.id))} />
          )}
          <Section title={t("Goals")} icon="ti-target-arrow">
            <AppraisalGoalsTable goals={review.goals} scale={review.rating_scale} showManager />
          </Section>
          <SelfAssessmentReadout review={review} />
          <ManagerEvaluationReadout review={review} />
          <CalibrationReadout review={review} />
          <ApprovalReadout review={review} />
          <AppraisalHistoryPanel review={review} />
        </div>
      )}
    </Modal>
  );
}
