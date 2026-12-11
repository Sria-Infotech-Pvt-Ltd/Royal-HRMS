"use client";

// Payslip emails on the Payslips step. Dispatch publishes the payslips in the portal at once and emails them afterwards, so
// "Dispatched" says nothing about the email: this shows each email's result, why the mail server refused, and "Resend emails".
// While payslip emails are switched off on the server (PAYSLIP_EMAIL_ENABLED, temporarily), dispatch emails nobody: each
// payslip shows as "Skipped", never as "Emailed", and the step says the payslips were processed without email.

import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import type { PayslipEmailStatus, PayslipEmailSummary } from "@/types/payroll";

const BADGE: Record<PayslipEmailStatus, { variant: string; icon: string; label: string }> = {
  sent:     { variant: "badge-success", icon: "ti-mail-check",            label: "Emailed" },
  failed:   { variant: "badge-error",   icon: "ti-mail-exclamation",      label: "Email failed" },
  sending:  { variant: "badge-info",    icon: "ti-loader-2 animate-spin", label: "Sending…" },
  not_sent: { variant: "badge-warn",    icon: "ti-mail-off",              label: "Not sent" },
  no_email: { variant: "badge-neutral", icon: "ti-mail-off",              label: "No email address" },
  skipped:  { variant: "badge-neutral", icon: "ti-mail-off",              label: "Skipped" },
};

// Full-width strips under the card header, like the step's other alerts.
const STRIP = { margin: 0, borderRadius: 0 } as const;
const STACK = { flex: 1, display: "flex", flexDirection: "column", gap: 2 } as const;

interface BadgeProps {
  status: PayslipEmailStatus | null | undefined;
  /** The mail server's reason when the email failed, shown on hover. */
  error?: string;
}

/** One payslip's email result, or a dash before the payslip is dispatched. */
export function PayslipEmailBadge({ status, error }: BadgeProps) {
  const t = useT();
  if (!status) return <span style={{ color: "var(--on-variant)" }}>—</span>;
  const badge = BADGE[status];
  return (
    <span className={`badge ${badge.variant}`} title={status === "failed" && error ? error : undefined}>
      <i className={`ti ${badge.icon}`} /> {t(badge.label)}
    </span>
  );
}

interface DispatchNoticeProps {
  isDispatched: boolean;
  /** Dispatched while payslip emails were switched off: published in the portal, nobody emailed. */
  isEmailSkipped: boolean;
  queryWindowClosesAt: string | null | undefined;
}

/** What dispatch did: published and emailed the payslips, or (emails switched off) published them in the portal only. */
export function PayslipDispatchNotice({ isDispatched, isEmailSkipped, queryWindowClosesAt }: DispatchNoticeProps) {
  const t = useT();
  if (!isDispatched) return null;
  const date = queryWindowClosesAt ? formatDate(queryWindowClosesAt) : "";
  if (isEmailSkipped) {
    return (
      <div className="alert alert-info" style={STRIP} role="status">
        <i className="ti ti-info-circle" />
        <div style={STACK}>
          <strong>{t("Payslips processed successfully. Email notifications are temporarily disabled. You can continue to mark this payroll as paid.")}</strong>
          {date && <span>{t("Employees can view their payslips in the portal and raise queries until {date}.", { date })}</span>}
        </div>
      </div>
    );
  }
  return (
    <div className="alert alert-success" style={STRIP}>
      <i className="ti ti-circle-check" />
      <span>{date ? t("All payslips dispatched. Employees have until {date} to raise queries.", { date }) : t("All payslips dispatched. Employees have the configured window to raise queries.")}</span>
    </div>
  );
}

interface NoticeProps {
  summary: PayslipEmailSummary | undefined;
  /** False while payslip emails are switched off on the server: nothing can be resent. */
  canResend: boolean;
  isResending: boolean;
  resendError: string | null;
  onResend: () => void;
}

/** How many emails are still going out, and how many did not go out with the mail server's reason and "Resend emails". */
export function PayslipEmailNotice({ summary, canResend, isResending, resendError, onResend }: NoticeProps) {
  const t = useT();
  const notSent = summary ? summary.failed + summary.not_sent : 0;
  return (
    <>
      {summary && summary.sending > 0 && (
        <div className="alert alert-info" style={STRIP} role="status">
          <i className="ti ti-loader-2 animate-spin" />
          <span>{t("Payslip emails still going out: {count}. This page updates by itself.", { count: summary.sending })}</span>
        </div>
      )}
      {summary && notSent > 0 && (
        <div className="alert alert-warn" style={STRIP}>
          <i className="ti ti-mail-exclamation" />
          <div style={STACK}>
            <strong>{t("Payslip emails not sent: {count}", { count: notSent })}</strong>
            {summary.latest_error && <span>{t("Mail server said: {reason}", { reason: summary.latest_error })}</span>}
            <span>{canResend
              ? t("Fix the mail settings in Settings → SMTP Settings (send a test email to check), then resend. Employees can already see their payslips in the portal.")
              : t("Email notifications are temporarily disabled, so payslip emails cannot be resent now.")}</span>
          </div>
          {canResend && (
            <button className="btn btn-filled btn-sm" onClick={onResend} disabled={isResending}>
              {isResending
                ? <><i className="ti ti-loader-2 animate-spin" /> {t("Resending…")}</>
                : <><i className="ti ti-mail-forward" /> {t("Resend emails")}</>}
            </button>
          )}
        </div>
      )}
      {resendError && (
        <div className="alert alert-error" style={STRIP}>
          <i className="ti ti-alert-circle" />
          <span>{resendError}</span>
        </div>
      )}
    </>
  );
}
