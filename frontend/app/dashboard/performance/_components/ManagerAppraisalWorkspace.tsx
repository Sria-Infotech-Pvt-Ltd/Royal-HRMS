"use client";

// Performance, as a reviewer sees it: every appraisal they review in the active cycles with the stage it is at. The ones
// waiting on them (goals to assign, a self-review to assess) are highlighted and open straight into the review dialog.

import { useState } from "react";
import { KpiTile, OverviewRow } from "@/components/dashboard/ModuleOverviewKit";
import { useT } from "@/hooks/useI18n";
import { useTeamReviews } from "@/hooks/useTeamReviews";
import { formatDate } from "@/lib/formatDate";
import { MANAGER_STAGES } from "@/lib/performanceHub";
import type { AppraisalReview } from "@/types/appraisal";
import TeamReviewModal from "./TeamReviewModal";

const needsGoals = (review: AppraisalReview) => !!review.allowed_actions.assign_goals && review.goals_required && review.goals.length === 0;
const isWaiting = (review: AppraisalReview) => MANAGER_STAGES[review.status].isMine || needsGoals(review);

export default function ManagerAppraisalWorkspace() {
  const t = useT();
  const team = useTeamReviews();
  const [openId, setOpenId] = useState<string | null>(null);

  const reviews = team.reviews;
  const waiting = reviews.filter(isWaiting).length;
  const selfDone = reviews.filter(review => review.self_submitted_at).length;
  const sentToHr = reviews.filter(review => review.manager_submitted_at).length;
  const cycleNames = Array.from(new Set(reviews.map(review => review.cycle_name)));
  const dueDates = reviews.map(review => review.cycle_manager_review_due).filter((value): value is string => !!value).sort();

  return (
    <div className="plain-stack">
      <div style={{ fontSize: 12.5, color: "var(--muted)", marginBottom: 8 }}>{t("Dashboard / Performance")}</div>
      <div className="pagehead">
        <div>
          <h1>{t("Appraisal")} <em>{t("review workspace")}</em></h1>
          <p className="lede">{t("Assign goals, assess your team's self-reviews, return them for changes, or send them to HR for calibration.")}</p>
        </div>
      </div>

      <div className="stats">
        <KpiTile label={t("ACTIVE CYCLE")} value={cycleNames.join(", ") || "—"} sub={dueDates[0] ? t("Manager reviews due {date}", { date: formatDate(dueDates[0]) }) : t("No active cycle")} tone="brand" />
        <KpiTile label={t("WAITING FOR YOU")} value={waiting} sub={t("Goals to assign or self-reviews to assess")} tone="warn" />
        <KpiTile label={t("SELF REVIEWS")} value={`${selfDone} / ${reviews.length}`} sub={t("Submitted by your team")} tone="ok" />
        <KpiTile label={t("SENT TO HR")} value={`${sentToHr} / ${reviews.length}`} sub={t("Your assessments")} tone="ok" />
      </div>

      <section className="module-card">
        <h2>{t("Your team's appraisals")}</h2>
        <p>{cycleNames.length > 0 ? t("{name} · one appraisal per team member.", { name: cycleNames.join(", ") }) : t("Appraisals appear here once HR launches a cycle.")}</p>

        {team.error && <div className="alert alert-error mb-16">{team.error}</div>}
        {team.isLoading && reviews.length === 0 ? (
          <p className="hint">{t("Loading…")}</p>
        ) : reviews.length === 0 ? (
          <div className="empty-state"><i className="ti ti-users" /><h3>{t("No reviews to show")}</h3>
            <p>{t("Either there is no active review cycle, or nobody currently reports to you.")}</p></div>
        ) : (
          <div className="module-list">
            {reviews.map(review => (
              <OverviewRow
                key={review.id}
                label={review.employee_name}
                sub={[review.employee_code, review.cycle_name, review.manager_next_checkin ? t("next check-in {date}", { date: formatDate(review.manager_next_checkin) }) : ""].filter(Boolean).join(" · ")}
                chip={needsGoals(review) ? t("Assign goals") : t(MANAGER_STAGES[review.status].label)}
                chipTone={isWaiting(review) ? "warn" : "success"}
                onOpen={() => setOpenId(review.id)}
              />
            ))}
          </div>
        )}
      </section>

      {openId && <TeamReviewModal reviewId={openId} onClose={() => setOpenId(null)} onChanged={team.reload} />}
    </div>
  );
}
