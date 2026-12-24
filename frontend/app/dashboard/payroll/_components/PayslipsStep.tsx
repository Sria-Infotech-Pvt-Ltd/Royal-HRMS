"use client";

import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useDispatchPayslips } from "@/hooks/useDispatchPayslips";
import { useRefetchWhileBusy } from "@/hooks/useRefetchWhileBusy";
import { useResendPayslipEmails } from "@/hooks/useResendPayslipEmails";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { formatDateTime } from "@/lib/formatDate";
import ConfirmModal from "@/components/ConfirmModal";
import type { EmployeePayslip, PayrollCycle, PayslipEmailSummary } from "@/types/payroll";
import { formatPayAmount as fmt } from "@/lib/formatMoney";
import { PayslipDispatchNotice, PayslipEmailBadge, PayslipEmailNotice } from "./PayslipEmails";
import "./payrollTable.css";

interface Props {
  cycleId: string;
  onNext: () => void;
  onBack: () => void;
}

// email_summary counts the whole cycle's dispatched payslips, not only this page. payslip_emails_enabled: whether dispatch
// emails the payslips right now (switched off on the server for now; an older server leaves it out, meaning on).
interface PagedResponse<T> { results: T[]; count: number; email_summary?: PayslipEmailSummary; payslip_emails_enabled?: boolean; }

type SlipStatus = EmployeePayslip["status"];

const STATUS_STYLE: Record<SlipStatus, { bg: string; text: string; label: string }> = {
  draft:        { bg: "bg-[var(--bg-mid)]",    text: "text-[var(--on-variant)]",    label: "Draft"        },
  sent:         { bg: "bg-[var(--info-c)]",    text: "text-[var(--info)]",    label: "Dispatched"   },
  acknowledged: { bg: "bg-[var(--primary-c)]",  text: "text-[var(--primary)]",  label: "Acknowledged" },
  queried:      { bg: "bg-[var(--warn-c)]",   text: "text-[var(--warn)]",   label: "Queried"      },
  resolved:     { bg: "bg-emerald-50", text: "text-emerald-700", label: "Resolved"     },
  paid:         { bg: "bg-[var(--success-c)]",   text: "text-[var(--success)]",   label: "Paid"         },
};

export default function PayslipsStep({ cycleId, onNext, onBack }: Props) {
  const t = useT();
  const { data: payslipPage, loading, refetch } =
    useFetch<PagedResponse<EmployeePayslip>>(API.payroll.cyclePayslips(cycleId));
  const { data: cycle, refetch: refetchCycle } = useFetch<PayrollCycle>(API.payroll.cycle(cycleId));
  const reload = useCallback(() => { refetch(); refetchCycle(); }, [refetch, refetchCycle]);

  const [showConfirm, setShowConfirm] = useState(false);
  const emailSummary = payslipPage?.email_summary;
  useRefetchWhileBusy((emailSummary?.sending ?? 0) > 0, refetch);
  const { resend, isResending, resendError } = useResendPayslipEmails(cycleId, refetch);
  const { dispatch, isDispatching, dispatchError } = useDispatchPayslips(cycleId, reload);
  const emailsEnabled = payslipPage?.payslip_emails_enabled !== false;
  // Dispatched while payslip emails were switched off: every payslip of the cycle is published, none emailed.
  const isEmailSkipped = (emailSummary?.skipped ?? 0) > 0;

  const payslips  = payslipPage?.results ?? [];
  const totalNet  = payslips.reduce((s, p) => s + Number(p.net_pay), 0);
  const allSent   = payslips.length > 0 && payslips.every(p => p.status !== "draft");
  const cycleDispatched = cycle?.status === "query_window_open" || allSent;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 0 }}>
      <div className="card">
        <div className="card-header">
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div style={{ width: 36, height: 36, borderRadius: "var(--radius)", background: "var(--bg-low)", display: "flex", alignItems: "center", justifyContent: "center" }}>
              <i className="ti ti-file-invoice" style={{ fontSize: 18, color: "var(--primary)" }} />
            </div>
            <div>
              <div className="card-title">{t("Dispatch Payslips")}</div>
              <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
                {t("{count} employees · Net:", { count: payslips.length })} <strong style={{ color: "var(--success)" }}>{fmt(totalNet)}</strong>
              </div>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {cycleDispatched ? (
              <span className="badge badge-success"><i className="ti ti-check" /> {t(isEmailSkipped ? "Dispatch Completed" : "Dispatched")}</span>
            ) : (
              <button
                className="btn btn-filled btn-sm"
                onClick={() => setShowConfirm(true)}
                disabled={isDispatching || payslips.length === 0}
              >
                {isDispatching
                  ? <><i className="ti ti-loader-2 animate-spin" /> {t("Dispatching…")}</>
                  : <><i className="ti ti-send" /> {t("Dispatch All")}</>}
              </button>
            )}
            <button className="btn btn-ghost btn-sm" onClick={reload} aria-label={t("Refresh")}><i className="ti ti-refresh" /></button>
          </div>
        </div>

        {dispatchError && (
          <div className="alert alert-error" style={{ margin: "0", borderRadius: 0 }}>
            <i className="ti ti-alert-circle" />
            <span>{dispatchError}</span>
          </div>
        )}

        <PayslipDispatchNotice isDispatched={cycleDispatched} isEmailSkipped={isEmailSkipped} queryWindowClosesAt={cycle?.query_window_closes_at} />
        <PayslipEmailNotice summary={emailSummary} canResend={emailsEnabled} isResending={isResending} resendError={resendError} onResend={resend} />

        {/* Only the first load shows the spinner: the list refetches while emails go out. */}
        {loading && !payslipPage ? (
          <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} />
          </div>
        ) : (
          <div className="table-wrap">
            <table className="pr-cards">
              <thead>
                <tr>
                  <th>{t("Employee")}</th>
                  <th style={{ textAlign: "right" }}>{t("Gross")}</th>
                  <th style={{ textAlign: "right" }}>{t("Deductions")}</th>
                  <th style={{ textAlign: "right" }}>{t("Net Salary")}</th>
                  <th>{t("Status")}</th>
                  <th>{t("Email")}</th>
                  <th>{t("Sent At")}</th>
                </tr>
              </thead>
              <tbody>
                {payslips.map(p => {
                  const style = STATUS_STYLE[p.status];
                  // Its email was skipped (payslip emails switched off): published in the portal only, never emailed.
                  const isSkipped = p.email_status === "skipped";
                  return (
                    <tr key={p.id}>
                      <td data-cell="name">
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                          <div style={{ width: 30, height: 30, borderRadius: "50%", background: "var(--primary)", color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 700 }}>
                            {p.employee_name.charAt(0)}
                          </div>
                          <div>
                            <div style={{ fontWeight: 600, fontSize: 13 }}>{p.employee_name}</div>
                            <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{p.department}</div>
                          </div>
                        </div>
                      </td>
                      <td data-label={t("Gross")} style={{ textAlign: "right", fontWeight: 600 }}>{fmt(p.gross_earnings)}</td>
                      <td data-label={t("Deductions")} style={{ textAlign: "right", color: "var(--error)" }}>{fmt(p.total_deductions)}</td>
                      <td data-label={t("Net Salary")} style={{ textAlign: "right", fontWeight: 700, color: "var(--success)" }}>{fmt(p.net_pay)}</td>
                      <td data-label={t("Status")}>
                        <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${style.bg} ${style.text}`}>
                          {t(isSkipped && p.status === "sent" ? "Dispatched (Internal)" : style.label)}
                        </span>
                      </td>
                      <td data-label={t("Email")}><PayslipEmailBadge status={p.email_status} error={p.email_error} /></td>
                      <td data-label={t("Sent At")} style={{ fontSize: 11, color: "var(--on-variant)" }}>
                        {isSkipped ? t("Not sent") : p.sent_at
                          ? formatDateTime(p.sent_at)
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
              {payslips.length > 0 && (
                <tfoot>
                  <tr style={{ background: "var(--bg-low)", borderTop: "2px solid var(--outline-v)" }}>
                    <td style={{ fontWeight: 700 }}>{t("Total ({count} employees)", { count: payslips.length })}</td>
                    <td style={{ textAlign: "right", fontWeight: 700 }}>{fmt(payslips.reduce((s, p) => s + Number(p.gross_earnings), 0))}</td>
                    <td style={{ textAlign: "right", fontWeight: 700, color: "var(--error)" }}>{fmt(payslips.reduce((s, p) => s + Number(p.total_deductions), 0))}</td>
                    <td style={{ textAlign: "right", fontWeight: 800, color: "var(--success)", fontSize: 15 }}>{fmt(totalNet)}</td>
                    <td colSpan={3} />
                  </tr>
                </tfoot>
              )}
            </table>

            {payslips.length === 0 && (
              <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>
                {t("No payslips found for this cycle.")}
              </div>
            )}
          </div>
        )}

        <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "flex-end", gap: 10 }}>
          <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
          <button
            className="btn btn-filled"
            onClick={onNext}
            disabled={!cycleDispatched}
            style={{ opacity: cycleDispatched ? 1 : 0.5 }}
          >
            {t("Continue to Mark as Paid")} <i className="ti ti-arrow-right" />
          </button>
        </div>
      </div>

      {showConfirm && (
        <ConfirmModal
          title={t("Dispatch payslips?")}
          body={!emailsEnabled
            ? t("This will publish this cycle's payslips (total net pay {amount}) in the portal. Email notifications are temporarily disabled, so no email will be sent. Employees will be able to view and query them immediately. This cannot be undone.", { amount: fmt(totalNet) })
            : payslips.length === 1
            ? t("This will email payslips to all {count} employee in this cycle (total net pay {amount}). Employees will be able to view and query them immediately. This cannot be undone.", { count: payslips.length, amount: fmt(totalNet) })
            : t("This will email payslips to all {count} employees in this cycle (total net pay {amount}). Employees will be able to view and query them immediately. This cannot be undone.", { count: payslips.length, amount: fmt(totalNet) })}
          confirmLabel={t("Dispatch All")}
          saving={isDispatching}
          onConfirm={() => { setShowConfirm(false); dispatch(); }}
          onCancel={() => setShowConfirm(false)}
        />
      )}
    </div>
  );
}
