"use client";

// Sending a birthday wish to a colleague, and which wishes this person has already sent (so the dashboard can show them as sent).

import { useCallback, useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useFetch } from "@/hooks/useFetch";
import { tr } from "@/lib/i18n/tr";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";

// clientApi rejects with its normalised error, which carries the server's own message.
type NormalisedError = { message?: string };

interface SentWishes { sent: { employee_id: string; date: string }[] }

export function useBirthdayWish() {
  const { showToast } = useToast();
  const { data, refetch } = useFetch<SentWishes>(API.notifications.birthdayWish);
  const [isSending, setIsSending] = useState(false);

  /** True once the wish for this person's birthday on `date` (YYYY-MM-DD) has gone out. */
  const hasSent = useCallback(
    (employeeId: string, date: string) => (data?.sent ?? []).some(wish => wish.employee_id === employeeId && wish.date === date),
    [data],
  );

  const send = useCallback(async (employeeId: string, message: string): Promise<boolean> => {
    setIsSending(true);
    try {
      const response = await clientApi.post(API.notifications.birthdayWish, { employee_id: employeeId, message });
      showToast((response.data as { message?: string }).message ?? tr("Sent"), "success");
      refetch();
      return true;
    } catch (err: unknown) {
      showToast((err as NormalisedError)?.message ?? tr("Could not save the change. Please try again."), "error");
      return false;
    } finally {
      setIsSending(false);
    }
  }, [refetch, showToast]);

  return { hasSent, send, isSending };
}
