"use client";

import { useCallback, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";

/**
 * "Resend emails" on the Payslips step. The server emails the payslip PDF again, on a background thread, to everyone in the
 * cycle whose email did not go out (refused by the mail server, or never tried); nobody is mailed twice. `onQueued` runs
 * once the server has accepted, to refetch the list, which then shows those payslips as going out.
 */
export function useResendPayslipEmails(cycleId: string, onQueued: () => void) {
  const [isResending, setIsResending] = useState(false);
  const [resendError, setResendError] = useState<string | null>(null);

  const resend = useCallback(async () => {
    setIsResending(true);
    setResendError(null);
    try {
      await clientApi.post(API.payroll.resendPayslipEmails(cycleId));
      onQueued();
    } catch (error: unknown) {
      // clientApi rejects with normaliseError's shape, whose `message` is the server's reason.
      setResendError((error as { message?: string })?.message ?? tr("Something went wrong. Please try again."));
    } finally {
      setIsResending(false);
    }
  }, [cycleId, onQueued]);

  return { resend, isResending, resendError };
}
