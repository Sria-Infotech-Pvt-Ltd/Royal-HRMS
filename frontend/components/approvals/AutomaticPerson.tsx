"use client";

import { useT } from "@/hooks/useI18n";
import type { AutomaticApprover } from "@/types/approvers";
import { personLine } from "./approverLabels";

interface Props {
  label: string;
  /** Where the answer comes from, shown as a small tag: the organisation chart, or the approval rule. */
  source: string;
  answer: AutomaticApprover | null | undefined;
  hint?: string;
}

/** A manager or approver nobody picks: the name the server found, or why there is nobody yet. */
export default function AutomaticPerson({ label, source, answer, hint }: Props) {
  const t = useT();
  const message = answer?.message ?? "";
  const isMissing = answer !== null && answer !== undefined && !answer.user;
  return (
    <div className="f">
      <label>{label} <span className="tag">{source}</span></label>
      <input className="finput auto" readOnly tabIndex={-1} aria-label={label} value={answer?.user ? personLine(answer.user) : isMissing ? t("Not assigned") : "—"} />
      {message && (
        <small role="status" className={isMissing ? "approver-note is-warning" : "approver-note"}>
          <i className={`ti ${isMissing ? "ti-alert-triangle" : "ti-info-circle"}`} aria-hidden="true" /> {message}
        </small>
      )}
      {hint && !message && <small style={{ display: "block", marginTop: 4, color: "var(--on-variant)" }}>{hint}</small>}
    </div>
  );
}
