"use client";

// Sign-in administration for one employee (Employee Directory and employee record): disable or enable their account (Change
// Password is useAdminChangePassword). The server checks every permission and guard (own account, higher access, last administrator); these
// hooks only carry the request, the in-flight state and the server's message.

import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import { tr } from "@/lib/i18n/tr";
import type { AccountAccessChangeResult } from "@/types/accountAccess";

interface Envelope<T> { message: string; data: T }

export type AccountAccessChange = "disable" | "enable";

/** Disable or enable sign-in. `submit` resolves to the server's confirmation message, or null after an error. */
export function useAccountAccessChange(employeeUuid: string) {
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(change: AccountAccessChange, reason: string): Promise<string | null> {
    if (isSaving) return null;   // a second click while the first is on its way does nothing
    setError(null);
    setIsSaving(true);
    try {
      const url = change === "disable" ? API.employees.accountDisable(employeeUuid) : API.employees.accountEnable(employeeUuid);
      const { data } = await clientApi.post<Envelope<AccountAccessChangeResult>>(url, { reason: reason.trim() });
      return data.message;
    } catch (err: unknown) {
      setError(parseApiError(err, tr("Could not update the account. Please try again.")).message);
      return null;
    } finally {
      setIsSaving(false);
    }
  }

  return { submit, isSaving, error };
}
