"use client";

// The confirmation shown on an employee's record: when it takes effect, how the e-mail went, and Confirm now / Resend / Cancel.

import { useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import { useFetch } from "@/hooks/useFetch";
import type { ConfirmationDetails } from "@/types/confirmation";

/** The e-mail goes out right after Apply, usually within seconds: look again until it has, but not for ever. */
const LOOK_AGAIN_MS = 4000;
const MAX_LOOKS = 15;

export interface ConfirmationOutcome { isOk: boolean; message: string }

export function useEmployeeConfirmation(employeeCode: string, canConfirm: boolean) {
  const details = useFetch<ConfirmationDetails>(canConfirm && employeeCode ? API.employees.confirmation(employeeCode) : null);
  const [isBusy, setBusy] = useState(false);
  const looks = useRef(0);
  const { data, refetchQuietly } = details;
  const record = data?.confirmation;
  const isOnItsWay = record?.status === "applied" && (record.email_state === "waiting" || record.email_state === "sending");

  useEffect(() => {
    if (!isOnItsWay || looks.current >= MAX_LOOKS) return;
    const timer = setTimeout(() => { looks.current += 1; refetchQuietly(); }, LOOK_AGAIN_MS);
    return () => clearTimeout(timer);
  }, [isOnItsWay, data, refetchQuietly]);   // `data` is new with every answer, which starts the next wait

  async function send(url: string, fallback: string): Promise<ConfirmationOutcome> {
    setBusy(true);
    try {
      const response = await clientApi.post<{ message?: string }>(url);
      return { isOk: true, message: response.data.message ?? "" };
    } catch (error: unknown) {
      return { isOk: false, message: parseApiError(error, fallback).message };
    } finally {
      setBusy(false);
      details.refetchQuietly();
    }
  }

  return {
    details: details.data, isBusy,
    resend: (fallback: string) => send(API.employees.confirmationResend(employeeCode), fallback),
    applyNow: (fallback: string) => send(API.employees.confirmationApplyNow(employeeCode), fallback),
    cancel: (fallback: string) => send(API.employees.confirmationCancel(employeeCode), fallback),
  };
}
