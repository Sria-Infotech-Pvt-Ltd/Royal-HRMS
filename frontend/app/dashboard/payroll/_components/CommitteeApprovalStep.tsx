"use client";

// Payroll wizard step between Validation and Payslips: the payroll team sees where the payroll committee's review of the calculated
// pay stands. Members decide on Approvals > Payroll Committee, never here; the payslips can be dispatched once it is approved.

import CommitteeReviewSummary from "@/components/payroll/CommitteeReviewSummary";
import { useCommitteeStatus } from "@/hooks/usePayrollCommittee";
import { useT } from "@/hooks/useI18n";
import { committeeState } from "@/lib/payrollCommittee";

interface Props {
  cycleId: string;
  onNext: () => void;
  onBack: () => void;
}

/** Cycles already past the review (dispatched or paid before the committee check was switched on) are not held back here. */
const PAST_REVIEW_STATUSES = new Set(["query_window_open", "paid", "closed"]);

export default function CommitteeApprovalStep({ cycleId, onNext, onBack }: Props) {
  const t = useT();
  const { data: status, loading, error, refetch } = useCommitteeStatus(cycleId);

  const isPastReview = status ? PAST_REVIEW_STATUSES.has(status.status) : false;
  const state = status ? committeeState(status) : "waiting";
  const canContinue = state === "approved" || isPastReview;

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title"><i className="ti ti-users-group" /> {t("Payroll Committee Approval")}</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            {t("The payroll committee reviews the calculated pay before payslips go to employees.")}
          </div>
        </div>
        <button className="btn btn-ghost btn-sm" onClick={refetch} title={t("Refresh status")} aria-label={t("Refresh status")}>
          <i className="ti ti-refresh" />
        </button>
      </div>

      <div className="card-body">
        {loading && !status ? (
          <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} />
          </div>
        ) : error || !status ? (
          <div className="alert alert-error"><i className="ti ti-alert-circle" /> {error ?? t("Could not load the committee review.")}</div>
        ) : status.totals.payslip_count === 0 ? (
          <div className="alert alert-info">
            <i className="ti ti-info-circle" />
            <span>{t("Calculate the payroll first. The committee reviews it once payslips are calculated.")}</span>
          </div>
        ) : (
          <>
            {isPastReview && !status.is_approved && (
              <div className="alert alert-info" style={{ marginBottom: 16 }}>
                <i className="ti ti-info-circle" />
                <span>{t("These payslips were dispatched before committee approval was required.")}</span>
              </div>
            )}
            <CommitteeReviewSummary status={status} />
            {state === "sent_back" && (
              <div className="alert alert-info" style={{ marginTop: 16 }}>
                <i className="ti ti-arrow-left" />
                <span>{t("Go back to fix what the committee asked for, then recalculate on the Calculation step.")}</span>
              </div>
            )}
            {state === "waiting" && !isPastReview && (
              <div style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 16 }}>
                <i className="ti ti-info-circle" style={{ marginRight: 6 }} aria-hidden="true" />
                {t("Committee members approve it from")} <strong>{t("HR Ops → Approvals → Payroll Committee")}</strong>.
              </div>
            )}
          </>
        )}
      </div>

      <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "flex-end", gap: 10 }}>
        <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        <button className="btn btn-filled" onClick={onNext} disabled={!canContinue} style={{ opacity: canContinue ? 1 : 0.5 }}>
          {t("Continue to Payslips")} <i className="ti ti-arrow-right" />
        </button>
      </div>
    </div>
  );
}
