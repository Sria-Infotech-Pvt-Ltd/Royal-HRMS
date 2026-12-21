"use client";

// The approver's two compensation decisions, kept apart from approving the appraisal itself: the increment
// (payroll.committee_approve) and the promotion (employees.approve). Approving takes the recommendation unless the
// approver enters a different figure; rejecting needs a reason. The server checks every rule again.

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import { formatScore } from "@/lib/performanceHub";
import type { AppraisalReview } from "@/types/appraisal";

type Choice = "approved" | "rejected";

interface IncrementValues { decision: Choice; basis: "percent" | "amount"; figure: string; effective_date: string; remarks: string }

interface FormProps {
  review: AppraisalReview;
  isBusy: boolean;
  onSubmit: (body: Record<string, string>) => void;
}

function recommendation(review: AppraisalReview): { basis: "percent" | "amount"; figure: string } {
  const percent = review.hr_increment_percent ?? (review.recommend_increment ? review.proposed_increment_percent : null);
  const amount = review.hr_increment_amount ?? (review.recommend_increment ? review.proposed_increment_amount : null);
  return percent ? { basis: "percent", figure: formatScore(percent) } : { basis: "amount", figure: amount ?? "" };
}

function DecisionChoice({ value, onChange, name }: { value: Choice; onChange: (value: Choice) => void; name: string }) {
  const t = useT();
  return (
    <div className="perf-choice" role="radiogroup" aria-label={name}>
      <label><input type="radio" checked={value === "approved"} onChange={() => onChange("approved")} /> {t("Approve")}</label>
      <label><input type="radio" checked={value === "rejected"} onChange={() => onChange("rejected")} /> {t("Reject")}</label>
    </div>
  );
}

export function IncrementDecisionForm({ review, isBusy, onSubmit }: FormProps) {
  const t = useT();
  const [values, setValues] = useState<IncrementValues>(() => ({ decision: "approved", ...recommendation(review), effective_date: "", remarks: "" }));
  const set = <Key extends keyof IncrementValues>(key: Key, value: IncrementValues[Key]) => setValues(previous => ({ ...previous, [key]: value }));
  const isApproving = values.decision === "approved";
  const isReady = isApproving ? !!values.effective_date : !!values.remarks.trim();
  const submit = () => onSubmit(isApproving
    ? { decision: "approved", [values.basis]: values.figure.trim(), effective_date: values.effective_date, remarks: values.remarks.trim() }
    : { decision: "rejected", remarks: values.remarks.trim() });

  return (
    <div className="perf-form">
      <DecisionChoice value={values.decision} onChange={value => set("decision", value)} name={t("Increment decision")} />
      <div className="ess-form">
        {isApproving && (
          <>
            <div className="ess-field">
              <label htmlFor="incBasis">{t("INCREMENT AS")}</label>
              <select id="incBasis" value={values.basis} onChange={event => set("basis", event.target.value === "amount" ? "amount" : "percent")}>
                <option value="percent">{t("Percentage of annual CTC")}</option>
                <option value="amount">{t("Amount (₹ a year)")}</option>
              </select>
            </div>
            <div className="ess-field">
              <label htmlFor="incFigure">{values.basis === "percent" ? t("APPROVED INCREMENT %") : t("APPROVED INCREMENT AMOUNT")}</label>
              <input id="incFigure" inputMode="decimal" value={values.figure} onChange={event => set("figure", event.target.value)} placeholder={t("Leave blank to use the recommendation")} />
            </div>
            <div className="ess-field">
              <label htmlFor="incDate">{t("EFFECTIVE FROM")}</label>
              <DateInput id="incDate" value={values.effective_date} onChange={isoDate => set("effective_date", isoDate)} />
            </div>
          </>
        )}
        <div className="ess-field">
          <label htmlFor="incRemarks">{isApproving ? t("REMARKS (OPTIONAL)") : t("REASON FOR REJECTING")}</label>
          <textarea id="incRemarks" value={values.remarks} maxLength={2000} onChange={event => set("remarks", event.target.value)} />
        </div>
      </div>
      <div className="appraisal-actions">
        <button type="button" className="btn btn-filled" disabled={isBusy || !isReady} onClick={submit}>{isBusy ? t("Working…") : t("Record increment decision")}</button>
      </div>
    </div>
  );
}

export function PromotionDecisionForm({ review, isBusy, onSubmit }: FormProps) {
  const t = useT();
  const recommended = review.hr_recommend_promotion && review.hr_proposed_designation ? review.hr_proposed_designation : review.proposed_designation;
  const [decision, setDecision] = useState<Choice>("approved");
  const [designation, setDesignation] = useState(recommended);
  const [remarks, setRemarks] = useState("");
  const isApproving = decision === "approved";
  const isReady = isApproving ? !!designation.trim() : !!remarks.trim();
  const submit = () => onSubmit({ decision, designation: isApproving ? designation.trim() : "", remarks: remarks.trim() });

  return (
    <div className="perf-form">
      <DecisionChoice value={decision} onChange={setDecision} name={t("Promotion decision")} />
      <div className="ess-form">
        {isApproving && (
          <div className="ess-field">
            <label htmlFor="proDesignation">{t("APPROVED DESIGNATION")}</label>
            <input id="proDesignation" maxLength={100} value={designation} onChange={event => setDesignation(event.target.value)} />
          </div>
        )}
        <div className="ess-field">
          <label htmlFor="proRemarks">{isApproving ? t("REMARKS (OPTIONAL)") : t("REASON FOR REJECTING")}</label>
          <textarea id="proRemarks" value={remarks} maxLength={2000} onChange={event => setRemarks(event.target.value)} />
        </div>
      </div>
      <p className="perf-muted">{t("Approving records the decision only; HR then updates the designation in the employee's record under Employees.")}</p>
      <div className="appraisal-actions">
        <button type="button" className="btn btn-filled" disabled={isBusy || !isReady} onClick={submit}>{isBusy ? t("Working…") : t("Record promotion decision")}</button>
      </div>
    </div>
  );
}
