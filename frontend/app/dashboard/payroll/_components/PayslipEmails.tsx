"use client";

// Payslip emails on the Payslips step. Dispatch publishes the payslips in the portal at once and emails them afterwards, so
// "Dispatched" says nothing about the email: this shows each email's result, why the mail server refused, and "Resend emails".

import { useT } from "@/hooks/useI18n";
import type { PayslipEmailStatus, PayslipEmailSummary } from "@/types/payroll";

const BADGE: Record<PayslipEmailStatus, { variant: string; icon: string; label: string }> = {
  sent:     { variant: "badge-success", icon: "ti-mail-check",            label: "Emailed" },
  failed:   { variant: "badge-error",   icon: "ti-mail-exclamation",      label: "Email failed" },
  sending:  { variant: "badge-info",    icon: "ti-loader-2 animate-spin", label: "Sending…" },
  not_sent: { variant: "badge-warn",    icon: "ti-mail-off",              label: "Not sent" },
  no_email: { variant: "badge-neutral", icon: "ti-mail-off",              label: "No email address" },
};

// Full-width strips under the card header, like the step's other alerts.
const STRIP = { margin: 0, borderRadius: 0 } as const;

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

interface NoticeProps {
  summary: PayslipEmailSummary | undefined;
  isResending: boolean;
  resendError: string | null;
  onResend: () => void;
}

/** How many emails are still going out, and how many did not go out with the mail server's reason and "Resend emails". */
export function PayslipEmailNotice({ summary, isResending, resendError, onResend }: NoticeProps) {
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
          <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 2 }}>
            <strong>{t("Payslip emails not sent: {count}", { count: notSent })}</strong>
            {summary.latest_error && <span>{t("Mail server said: {reason}", { reason: summary.latest_error })}</span>}
            <span>{t("Fix the mail settings in Settings → SMTP Settings (send a test email to check), then resend. Employees can already see their payslips in the portal.")}</span>
          </div>
          <button className="btn btn-filled btn-sm" onClick={onResend} disabled={isResending}>
            {isResending
              ? <><i className="ti ti-loader-2 animate-spin" /> {t("Resending…")}</>
              : <><i className="ti ti-mail-forward" /> {t("Resend emails")}</>}
          </button>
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
