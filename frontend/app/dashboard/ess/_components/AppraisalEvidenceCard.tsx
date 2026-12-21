"use client";

// Evidence files for the self-review (JPG, PNG, WebP or PDF, up to 5 MB each, at most 10): attach them to a goal or to
// the appraisal as a whole while the self-review is open. The server checks the type, size and count again.

import { useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import type { MyAppraisalState } from "@/hooks/useMyAppraisal";
import { API } from "@/lib/api/endpoints";
import { API_BASE } from "@/lib/config";
import type { AppraisalReview } from "@/types/appraisal";

const ACCEPT = ".jpg,.jpeg,.png,.webp,.pdf";
const MAX_BYTES = 5 * 1024 * 1024;
const MAX_FILES = 10;

interface Props {
  review: AppraisalReview;
  state: MyAppraisalState;
}

export default function AppraisalEvidenceCard({ review, state }: Props) {
  const t = useT();
  const [goalId, setGoalId] = useState("");
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const canEdit = !!review.allowed_actions.upload_evidence;
  const goalTitle = (id: string | null) => review.goals.find(goal => goal.id === id)?.title ?? t("Whole appraisal");

  const upload = async (file: File | undefined) => {
    setProblem("");
    if (!file) return;
    if (file.size > MAX_BYTES) { setProblem(t("The file is larger than 5 MB.")); return; }
    await state.uploadEvidence(file, goalId);
    if (input.current) input.current.value = "";
  };

  return (
    <div className="card mb-16">
      <div className="card-header"><div className="card-title"><i className="ti ti-paperclip" /> {t("Evidence")}</div></div>
      <div style={{ padding: "4px 20px 16px" }}>
        {review.attachments.length === 0 ? <p className="perf-muted">{t("No evidence files were uploaded.")}</p> : (
          <ul className="perf-files">
            {review.attachments.map(file => (
              <li key={file.id}>
                <i className="ti ti-file" aria-hidden="true" />
                <a href={`${API_BASE}${API.performance.reviewAttachmentDetail(review.id, file.id)}`} target="_blank" rel="noopener noreferrer">{file.original_name}</a>
                <span className="perf-muted">{goalTitle(file.goal)}</span>
                {canEdit && (
                  <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Remove {name}", { name: file.original_name })} disabled={state.busy !== ""} onClick={() => state.removeEvidence(file.id)}>
                    <i className="ti ti-trash" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {canEdit && review.attachments.length < MAX_FILES && (
          <div className="perf-upload">
            <select className="field-input field-select" aria-label={t("Evidence for")} value={goalId} onChange={event => setGoalId(event.target.value)}>
              <option value="">{t("Whole appraisal")}</option>
              {review.goals.map(goal => <option key={goal.id} value={goal.id}>{goal.title}</option>)}
            </select>
            <input ref={input} type="file" accept={ACCEPT} aria-label={t("Choose a file")} disabled={state.busy !== ""} onChange={event => upload(event.target.files?.[0])} />
            <span className="perf-muted">{state.busy === "upload" ? t("Uploading…") : t("JPG, PNG, WebP or PDF, up to 5 MB.")}</span>
          </div>
        )}
        {problem && <div className="alert alert-error" role="alert">{problem}</div>}
      </div>
    </div>
  );
}
