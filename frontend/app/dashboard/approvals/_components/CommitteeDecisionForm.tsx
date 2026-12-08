"use client";

// A payroll committee member's decision on one calculated payroll: approve (confirmed, showing what is being approved) or send it
// back with a reason. One payroll at a time, never in bulk: this releases salaries.

import { useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import { useT } from "@/hooks/useI18n";
import { canSubmitDecision, formatInr } from "@/lib/payrollCommittee";
import type { CommitteeDecisionChoice, CommitteeStatus } from "@/types/payrollCommittee";

interface Props {
  status: CommitteeStatus;
  monthLabel: string;
  isDeciding: boolean;
  error: string | null;
  onDecide: (decision: CommitteeDecisionChoice, note: string) => void;
}

export default function CommitteeDecisionForm({ status, monthLabel, isDeciding, error, onDecide }: Props) {
  const t = useT();
  const [note, setNote] = useState("");
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const canSendBack = canSubmitDecision(true, note);

  function approve() {
    setIsConfirmOpen(false);
    onDecide("approve", note);
  }

  return (
    <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", background: "var(--bg)", display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ fontSize: 13, fontWeight: 600 }}>
        <i className="ti ti-user-check" style={{ marginRight: 6, color: "var(--primary)" }} aria-hidden="true" />
        {t("Your review is needed: approve this payroll, or send it back with what must be corrected.")}
      </div>
      {error && <div className="alert alert-error"><i className="ti ti-alert-circle" /> {error}</div>}
      <textarea
        className="field-input"
        rows={3}
        maxLength={2000}
        placeholder={t("Note (required to send back)")}
        aria-label={t("Note (required to send back)")}
        value={note}
        onChange={event => setNote(event.target.value)}
        style={{ resize: "vertical" }}
      />
      <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, flexWrap: "wrap" }}>
        <button
          className="btn btn-ghost"
          onClick={() => onDecide("send_back", note)}
          disabled={isDeciding || !canSendBack}
          title={canSendBack ? undefined : t("Write what must be corrected first.")}
        >
          <i className="ti ti-arrow-back-up" /> {t("Send back")}
        </button>
        <button className="btn btn-filled" onClick={() => setIsConfirmOpen(true)} disabled={isDeciding}>
          {isDeciding
            ? <><i className="ti ti-loader-2 animate-spin" /> {t("Saving…")}</>
            : <><i className="ti ti-check" /> {t("Approve payroll")}</>}
        </button>
      </div>

      {isConfirmOpen && (
        <ConfirmModal
          title={t("Approve {month} payroll?", { month: monthLabel })}
          body={t("You are approving net pay of {amount} for {count} employees. Once the committee has approved, the payslips can be sent to employees.", {
            amount: formatInr(status.totals.net), count: status.totals.payslip_count,
          })}
          confirmLabel={t("Approve payroll")}
          saving={isDeciding}
          onConfirm={approve}
          onCancel={() => setIsConfirmOpen(false)}
        />
      )}
    </div>
  );
}
