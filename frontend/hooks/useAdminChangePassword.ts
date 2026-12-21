"use client";

// Employees > Actions > Change Password: an administrator sets an employee's password directly. The server applies the
// password rules, ends the employee's sessions, audits the change and e-mails the employee that it happened (never the
// password). One request at a time: a second click while the first is on its way does nothing. After a success the password is
// kept in this tab's memory until a refresh or sign-out (lib/oneTimePasswords), for Organization > Admin Changed Employee
// Passwords to show.

import { useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import { getStoredUser } from "@/lib/auth";
import { rememberOneTimePassword } from "@/lib/oneTimePasswords";
import { tr } from "@/lib/i18n/tr";
import type { AdminChangePasswordDetails, AdminChangePasswordOutcome, AdminChangePasswordResult } from "@/types/accountAccess";

interface Envelope<T> { message: string; data: T }

export function useAdminChangePassword(employeeUuid: string) {
  const url = API.employees.changePassword(employeeUuid);
  const details = useFetch<AdminChangePasswordDetails>(url);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AdminChangePasswordOutcome | null>(null);
  const inFlight = useRef(false);

  async function submit(password: string, confirmPassword: string): Promise<AdminChangePasswordOutcome | null> {
    if (inFlight.current) return null;
    inFlight.current = true;
    setError(null);
    setIsSaving(true);
    try {
      const { data } = await clientApi.post<Envelope<AdminChangePasswordResult>>(url, {
        password, confirm_password: confirmPassword,
      });
      const administrator = getStoredUser();
      if (administrator) {
        rememberOneTimePassword(employeeUuid, { password, changeId: data.data.change_id, assignedBy: administrator.userId });
      }
      const outcome = { message: data.message, emailSent: data.data.email_sent };
      setResult(outcome);
      return outcome;
    } catch (err: unknown) {
      setError(parseApiError(err, tr("Could not change the password. Please try again.")).message);
      return null;
    } finally {
      inFlight.current = false;
      setIsSaving(false);
    }
  }

  return {
    employee: details.data?.employee ?? null, loading: details.loading, loadError: details.error,
    submit, isSaving, error, result,
  };
}
