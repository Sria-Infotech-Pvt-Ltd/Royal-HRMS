"use client";

import type { PayrollCycle } from "@/types/payroll";
import { STATUS_BADGE, STATUS_LABEL, UNCANCELLABLE, PENDING_CYCLES_SECTION_ID, cyclePeriodLabel } from "./payrollDashboardShared";
import { formatDate } from "@/lib/formatDate";
import { useT } from "@/hooks/useI18n";
import "./payrollTable.css";

interface PendingCyclesCardProps {
  pending: PayrollCycle[];
  canResume: boolean;
  onResumeCycle: (id: string, status: string, cycleStart?: string) => void;
  onCancelCycle: (cycle: PayrollCycle) => void;
}

export default function PendingCyclesCard({ pending, canResume, onResumeCycle, onCancelCycle }: PendingCyclesCardProps) {
  const t = useT();
  return (
    <div className="card" id={PENDING_CYCLES_SECTION_ID}>
      <div className="card-header">
        <div className="card-title">
          <i className="ti ti-alert-circle" style={{ color: "var(--warn)" }} />
          {" "}{pending.length === 1 ? t("Action Required — {count} Pending Cycle", { count: pending.length }) : t("Action Required — {count} Pending Cycles", { count: pending.length })}
        </div>
      </div>
      <div className="table-wrap">
        <table className="pr-cards">
          <thead>
            <tr>
              <th>{t("Period")}</th><th>{t("Branch")}</th><th>{t("Pay Date")}</th><th>{t("Status")}</th>
              <th>{t("Payslips")}</th><th />
            </tr>
          </thead>
          <tbody>
            {pending.map(c => (
              <tr key={c.id} style={{ cursor: canResume ? "pointer" : "default" }} onClick={canResume ? () => onResumeCycle(c.id, c.status, c.cycle_start) : undefined}>
                <td data-cell="name" style={{ fontWeight: 600 }}>
                  {cyclePeriodLabel(c)}
                </td>
                <td data-label={t("Branch")} style={{ fontSize: 13, color: "var(--on-variant)", whiteSpace: "nowrap" }}>
                  <i className="ti ti-building" aria-hidden="true" style={{ marginRight: 5 }} />{c.branch_name ?? t("All branches")}
                </td>
                <td data-label={t("Pay Date")}>{formatDate(c.pay_date)}</td>
                <td data-label={t("Status")}><span className={STATUS_BADGE[c.status] ?? "badge badge-neutral"}>{STATUS_LABEL[c.status] ? t(STATUS_LABEL[c.status]) : c.status}</span></td>
                <td data-label={t("Payslips")}>{c.payslip_count}</td>
                <td data-cell="actions" onClick={e => e.stopPropagation()}>
                  {!UNCANCELLABLE.includes(c.status) && (
                    <button className="btn btn-ghost btn-sm" style={{ color: "var(--error)", fontSize: 12 }} onClick={() => onCancelCycle(c)} title={t("Cancel this cycle")}>
                      <i className="ti ti-ban" /> {t("Cancel")}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
