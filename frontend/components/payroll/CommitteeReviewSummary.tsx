"use client";

// What the payroll committee reviews for one calculated cycle: the totals against the previous cycle, per-department totals (never
// one person's pay), how many approvals are in, and who decided. Shared by the payroll wizard step and Approvals > Payroll Committee.

import { KpiTile } from "@/components/dashboard/ModuleOverviewKit";
import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import { approvalsStillNeeded, committeeState, formatChange, formatInr, percentChange } from "@/lib/payrollCommittee";
import type { CommitteeStatus } from "@/types/payrollCommittee";
import CommitteeDecisionTrail from "./CommitteeDecisionTrail";

interface Props {
  status: CommitteeStatus;
}

const SECTION_LABEL = { fontSize: 12, fontWeight: 700, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: ".05em", marginBottom: 8 } as const;

function ProgressBanner({ status }: Props) {
  const t = useT();
  const state = committeeState(status);
  const stillNeeded = approvalsStillNeeded(status);
  if (state === "approved") {
    return (
      <div className="alert alert-success">
        <i className="ti ti-circle-check" />
        <span>{t("Approved by the payroll committee on {date}.", { date: status.approved_at ? formatDate(status.approved_at) : "" })}</span>
      </div>
    );
  }
  if (state === "sent_back") {
    return (
      <div className="alert alert-warn">
        <i className="ti ti-arrow-back-up" />
        <span>{t("Sent back by the payroll committee. Correct the payroll and recalculate; the committee then reviews it again.")}</span>
      </div>
    );
  }
  return (
    <div className="alert alert-info">
      <i className="ti ti-clock" />
      <span>
        {t("{approved} of {required} committee approvals.", { approved: status.approved_count, required: status.required_approvals })}{" "}
        {stillNeeded === 1 ? t("1 more approval is needed.") : t("{count} more approvals are needed.", { count: stillNeeded })}
      </span>
    </div>
  );
}

export default function CommitteeReviewSummary({ status }: Props) {
  const t = useT();
  const { totals, previous } = status;
  const netChange = previous ? percentChange(totals.net, previous.net) : null;
  const previousMonth = previous ? formatDate(previous.cycle_start) : "";
  const netSub = netChange === null
    ? t("No earlier payroll to compare")
    : t("{change} vs the payroll of {date}", { change: formatChange(netChange), date: previousMonth });
  const headcountSub = previous
    ? t("{count} in the payroll of {date}", { count: previous.payslip_count, date: previousMonth })
    : t("No earlier payroll to compare");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <ProgressBanner status={status} />

      <div className="stats">
        <KpiTile label={t("Employees paid")} value={totals.payslip_count} sub={headcountSub} />
        <KpiTile label={t("Gross pay")} value={formatInr(totals.gross)} sub={t("Before deductions")} />
        <KpiTile label={t("Deductions")} value={formatInr(totals.deductions)} sub={t("Statutory and other")} tone="warn" />
        <KpiTile label={t("Net pay")} value={formatInr(totals.net)} sub={netSub} tone="ok" />
      </div>

      {status.departments.length > 0 && (
        <div>
          <div style={SECTION_LABEL}>{t("Net pay by department")}</div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("Department")}</th>
                  <th style={{ textAlign: "right" }}>{t("Employees")}</th>
                  <th style={{ textAlign: "right" }}>{t("Net pay")}</th>
                </tr>
              </thead>
              <tbody>
                {status.departments.map(row => (
                  <tr key={row.department || "none"}>
                    <td>{row.department || t("No department")}</td>
                    <td style={{ textAlign: "right" }}>{row.headcount}</td>
                    <td style={{ textAlign: "right", fontWeight: 600 }}>{formatInr(row.net)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {status.processed_by_name && status.processed_at && (
        <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
          <i className="ti ti-calculator" style={{ marginRight: 6 }} aria-hidden="true" />
          {t("Calculated by {name} on {date}", { name: status.processed_by_name, date: formatDate(status.processed_at) })}
        </div>
      )}

      <CommitteeDecisionTrail decisions={status.decisions} supersededCount={status.superseded_count} />
    </div>
  );
}
