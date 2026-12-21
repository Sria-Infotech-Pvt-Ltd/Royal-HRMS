"use client";

// The record around an appraisal: its evidence files, the employee's earlier appraisals (HR and approvers only; the API
// sends none to anyone else) and the activity history, newest first. Files open through the API, which checks access
// and redirects to a short-lived signed link.

import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { API_BASE } from "@/lib/config";
import { formatDate, formatDateTime } from "@/lib/formatDate";
import { formatScore } from "@/lib/performanceHub";
import type { AppraisalReview } from "@/types/appraisal";
import { Section } from "./AppraisalFacts";

type HistorySource = Pick<AppraisalReview, "id" | "attachments" | "previous_appraisals" | "activity_history">;

export function EvidenceList({ review }: { review: Pick<AppraisalReview, "id" | "attachments"> }) {
  const t = useT();
  if (review.attachments.length === 0) return <p className="perf-muted">{t("No evidence files were uploaded.")}</p>;
  return (
    <ul className="perf-files">
      {review.attachments.map(file => (
        <li key={file.id}>
          <i className="ti ti-paperclip" aria-hidden="true" />
          <a href={`${API_BASE}${API.performance.reviewAttachmentDetail(review.id, file.id)}`} target="_blank" rel="noopener noreferrer">{file.original_name}</a>
          <span className="perf-muted">{t("{name} · {date}", { name: file.uploaded_by_name, date: formatDate(file.created_at) })}</span>
        </li>
      ))}
    </ul>
  );
}

function PreviousAppraisals({ review }: { review: HistorySource }) {
  const t = useT();
  if (review.previous_appraisals.length === 0) return null;
  return (
    <Section title={t("Previous appraisals")} icon="ti-history-toggle">
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t("Cycle")}</th><th>{t("Final rating")}</th><th>{t("Score")}</th><th>{t("Increment")}</th><th>{t("Promotion")}</th></tr></thead>
          <tbody>
            {review.previous_appraisals.map(item => (
              <tr key={`${item.cycle_name}-${item.period_end}`}>
                <td>{item.cycle_name}<span className="perf-muted"> · {formatDate(item.period_end)}</span></td>
                <td>{item.final_rating || "—"}</td>
                <td>{formatScore(item.final_score) || "—"}</td>
                <td>{item.approved_increment_percent ? `${formatScore(item.approved_increment_percent)}%` : "—"}</td>
                <td>{item.approved_designation || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

export function ActivityList({ review }: { review: Pick<AppraisalReview, "activity_history"> }) {
  const t = useT();
  if (review.activity_history.length === 0) return <p className="perf-muted">{t("No activity yet.")}</p>;
  return (
    <ul className="perf-activity">
      {review.activity_history.map(entry => (
        <li key={`${entry.at}-${entry.label}`}>
          <strong>{t(entry.label)}</strong>
          <span className="perf-muted">{t("{name} · {date}", { name: entry.actor, date: formatDateTime(entry.at) })}</span>
          {entry.note && <p className="appraisal-read">{entry.note}</p>}
        </li>
      ))}
    </ul>
  );
}

export default function AppraisalHistoryPanel({ review }: { review: HistorySource }) {
  const t = useT();
  return (
    <>
      <Section title={t("Evidence")} icon="ti-paperclip"><EvidenceList review={review} /></Section>
      <PreviousAppraisals review={review} />
      <Section title={t("Activity history")} icon="ti-history"><ActivityList review={review} /></Section>
    </>
  );
}
