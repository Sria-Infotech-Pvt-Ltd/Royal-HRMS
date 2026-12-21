"use client";

// The steps HR and approvers can take on an open appraisal. Only the steps the API lists in `allowed_actions` are shown
// (the server checks the same rules again when a step is sent).

import { useState } from "react";
import { confirmDialog } from "@/components/DialogProvider";
import { Section } from "@/components/performance/AppraisalFacts";
import ReasonAction from "@/components/performance/ReasonAction";
import EmployeePickerField, { type PickedEmployee } from "@/app/dashboard/separation/_components/EmployeePickerField";
import { useT } from "@/hooks/useI18n";
import type { AppraisalReviewState } from "@/hooks/useAppraisalReview";
import { API } from "@/lib/api/endpoints";
import type { AppraisalReview } from "@/types/appraisal";
import CalibrationForm from "./CalibrationForm";
import { IncrementDecisionForm, PromotionDecisionForm } from "./DecisionForms";

interface PanelProps {
  review: AppraisalReview;
  state: AppraisalReviewState;
}

function AssignReviewer({ review, state }: PanelProps) {
  const t = useT();
  const [picked, setPicked] = useState<PickedEmployee | null>(null);
  const assign = async () => {
    if (picked && await state.send("assign", "post", API.performance.assignReviewer(review.id), { reviewer: picked.uuid })) setPicked(null);
  };
  return (
    <div className="perf-form">
      <p className="perf-muted">
        {review.manager_name ? t("Current reviewer: {name}.", { name: review.manager_name }) : t("This employee has no reporting manager. Assign who reviews this appraisal.")}
      </p>
      <EmployeePickerField value={picked} onChange={setPicked} disabled={state.busy !== ""} />
      <div className="appraisal-actions">
        <button type="button" className="btn btn-outline" onClick={assign} disabled={!picked?.uuid || state.busy !== ""}>
          {state.busy === "assign" ? t("Working…") : <><i className="ti ti-user-share" /> {t("Assign reviewer")}</>}
        </button>
      </div>
    </div>
  );
}

export function HrActionPanel({ review, state }: PanelProps) {
  const t = useT();
  const can = review.allowed_actions;
  const isBusy = state.busy !== "";
  const post = (key: string, url: string, body?: object) => state.send(key, "post", url, body);
  const publish = async () => {
    if (await confirmDialog(t("Publish this appraisal to {name}? They will see the final rating, feedback and approved outcome, but no confidential remarks.", { name: review.employee_name }))) {
      await post("publish", API.performance.publishReview(review.id));
    }
  };
  if (!can.calibrate && !can.return_to_manager && !can.assign_reviewer && !can.publish && !can.cancel) return null;
  return (
    <>
      {can.calibrate && (
        <Section title={t("HR calibration")} icon="ti-scale" note={t("Accept or adjust the manager rating, then forward it.")}>
          <CalibrationForm review={review} isBusy={state.busy === "calibrate"} onSubmit={values => post("calibrate", API.performance.calibrateReview(review.id), values)} />
        </Section>
      )}
      {can.assign_reviewer && <Section title={t("Reviewer")} icon="ti-user-check"><AssignReviewer review={review} state={state} /></Section>}
      <div className="appraisal-actions">
        {can.publish && (
          <button type="button" className="btn btn-filled" onClick={publish} disabled={isBusy}>
            {state.busy === "publish" ? t("Publishing…") : <><i className="ti ti-send" /> {t("Publish to employee")}</>}
          </button>
        )}
        {can.return_to_manager && (
          <ReasonAction label={t("Return to manager")} icon="ti-arrow-back-up" prompt={t("What should the manager correct?")} confirmLabel={t("Return to manager")}
            isBusy={state.busy === "return_to_manager"} onSubmit={reason => post("return_to_manager", API.performance.returnToManager(review.id), { reason })} />
        )}
        {can.cancel && (
          <ReasonAction label={t("Cancel appraisal")} icon="ti-ban" tone="danger" prompt={t("Why is this appraisal being cancelled?")} confirmLabel={t("Cancel appraisal")}
            isBusy={state.busy === "cancel"} onSubmit={reason => post("cancel", API.performance.cancelReview(review.id), { reason })} />
        )}
      </div>
    </>
  );
}

export function ApproverActionPanel({ review, state }: PanelProps) {
  const t = useT();
  const can = review.allowed_actions;
  const post = (key: string, url: string, body?: object) => state.send(key, "post", url, body);
  if (!can.approve && !can.return_to_hr && !can.decide_increment && !can.decide_promotion) return null;
  return (
    <>
      {(can.approve || can.return_to_hr) && (
        <Section title={t("Final approval")} icon="ti-gavel" note={t("Approving the appraisal is separate from the increment and promotion decisions below.")}>
          <div className="appraisal-actions">
            {can.approve && (
              <ReasonAction label={t("Approve appraisal")} icon="ti-check" tone="filled" isRequired={false} prompt={t("Final remarks (optional)")} confirmLabel={t("Approve appraisal")}
                isBusy={state.busy === "approve"} onSubmit={remarks => post("approve", API.performance.approveReview(review.id), { remarks })} />
            )}
            {can.return_to_hr && (
              <ReasonAction label={t("Return to HR")} icon="ti-arrow-back-up" prompt={t("What should HR correct?")} confirmLabel={t("Return to HR")}
                isBusy={state.busy === "return_to_hr"} onSubmit={reason => post("return_to_hr", API.performance.returnToHR(review.id), { reason })} />
            )}
          </div>
        </Section>
      )}
      {can.decide_increment && (
        <Section title={t("Increment decision")} icon="ti-trending-up">
          <IncrementDecisionForm review={review} isBusy={state.busy === "increment"} onSubmit={body => post("increment", API.performance.incrementDecision(review.id), body)} />
        </Section>
      )}
      {can.decide_promotion && (
        <Section title={t("Promotion decision")} icon="ti-award">
          <PromotionDecisionForm review={review} isBusy={state.busy === "promotion"} onSubmit={body => post("promotion", API.performance.promotionDecision(review.id), body)} />
        </Section>
      )}
    </>
  );
}
