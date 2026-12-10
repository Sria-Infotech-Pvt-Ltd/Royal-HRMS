"use client";

// Approvals > Payroll Committee: the calculated payrolls waiting for the committee (L1), and the selected one's review with the
// member's decision. The server decides who may decide what (services_committee.py) and says why when they may not.

import { useCallback, useState } from "react";
import EmptyState from "@/components/EmptyState";
import CommitteeReviewSummary from "@/components/payroll/CommitteeReviewSummary";
import { useT } from "@/hooks/useI18n";
import { useCommitteeDecision, useCommitteeQueue, useCommitteeStatus } from "@/hooks/usePayrollCommittee";
import { formatDate } from "@/lib/formatDate";
import { formatInr } from "@/lib/payrollCommittee";
import type { CommitteeQueueItem } from "@/types/payrollCommittee";
import CommitteeDecisionForm from "./CommitteeDecisionForm";

const monthOf = (date: string) => new Date(date).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

function QueueChip({ item }: { item: CommitteeQueueItem }) {
  const t = useT();
  if (item.can_decide) return <span className="badge badge-warn">{t("Your review needed")}</span>;
  if (item.is_sent_back) return <span className="badge badge-neutral">{t("Sent back")}</span>;
  return <span className="badge badge-info">{t("{approved} of {required} approved", { approved: item.approved_count, required: item.required_approvals })}</span>;
}

export default function PayrollCommitteeTab() {
  const t = useT();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const { data: queue, loading: isQueueLoading, error: queueError, refetch: refetchQueue } = useCommitteeQueue();
  const { data: status, loading: isStatusLoading, refetch: refetchStatus } = useCommitteeStatus(selectedId);

  const onDecided = useCallback((message: string) => {
    setSuccessMessage(message || t("Your decision is recorded."));
    refetchStatus();
    refetchQueue();
  }, [refetchQueue, refetchStatus, t]);
  const { decide, isDeciding, decideError, clearDecideError } = useCommitteeDecision(selectedId, onDecided);

  function select(cycleId: string) {
    setSelectedId(cycleId);
    setSuccessMessage(null);
    clearDecideError();
  }

  if (isQueueLoading && !queue) {
    return <div style={{ padding: 40, textAlign: "center", color: "var(--on-variant)" }}><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 22 }} /></div>;
  }
  if (queueError) return <div className="alert alert-error"><i className="ti ti-alert-circle" /> {queueError}</div>;

  const items = queue?.results ?? [];
  if (items.length === 0 && !selectedId) {
    return <EmptyState icon="ti-users-group" title={t("No payroll is waiting for the committee.")} description={t("Calculated payrolls appear here for review before payslips go to employees.")} />;
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      {successMessage && <div className="alert alert-success"><i className="ti ti-circle-check" /> {successMessage}</div>}

      <div>
        <div style={{ fontSize: 12, fontWeight: 700, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: ".05em", marginBottom: 8 }}>
          {t("Payrolls to review")}
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: 10 }}>
          {items.map(item => (
            <button
              key={item.cycle_id}
              type="button"
              aria-pressed={selectedId === item.cycle_id}
              onClick={() => select(item.cycle_id)}
              className="card"
              style={{
                textAlign: "left", padding: "12px 14px", cursor: "pointer", display: "flex", flexDirection: "column", gap: 4,
                border: `1.5px solid ${selectedId === item.cycle_id ? "var(--primary)" : "var(--outline-v)"}`,
              }}
            >
              <b style={{ fontSize: 14 }}>{monthOf(item.cycle_start)}</b>
              <small style={{ color: "var(--on-variant)" }}>{item.branch_name ?? t("All Company Codes")} · {t("Pay date: {date}", { date: formatDate(item.pay_date) })}</small>
              <small>{t("{count} employees · Net {amount}", { count: item.payslip_count, amount: formatInr(item.net_total) })}</small>
              <span><QueueChip item={item} /></span>
            </button>
          ))}
        </div>
      </div>

      {selectedId && (
        <div className="card">
          {isStatusLoading && !status ? (
            <div style={{ padding: 32, textAlign: "center", color: "var(--on-variant)" }}><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 22 }} /></div>
          ) : status ? (
            <>
              <div style={{ padding: "14px 20px", borderBottom: "1px solid var(--outline-v)" }}>
                <div style={{ fontWeight: 700, fontSize: 15 }}>{t("Payroll — {month}", { month: monthOf(status.cycle_start) })}</div>
                <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 2 }}>
                  {formatDate(status.cycle_start)} → {formatDate(status.cycle_end)} · {t("Pay date {date}", { date: formatDate(status.pay_date) })}
                </div>
              </div>
              <div style={{ padding: 20 }}><CommitteeReviewSummary status={status} /></div>
              {status.can_decide ? (
                <CommitteeDecisionForm status={status} monthLabel={monthOf(status.cycle_start)} isDeciding={isDeciding} error={decideError} onDecide={decide} />
              ) : status.decide_block_reason && !status.is_approved && !status.is_sent_back ? (
                <div style={{ padding: "14px 20px", borderTop: "1px solid var(--outline-v)", fontSize: 13, color: "var(--on-variant)" }}>
                  <i className="ti ti-info-circle" style={{ marginRight: 6 }} aria-hidden="true" />{status.decide_block_reason}
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      )}
    </div>
  );
}
