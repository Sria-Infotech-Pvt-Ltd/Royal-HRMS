"use client";

import { useCallback, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";

/**
 * "Dispatch All" on the Payslips step: the server publishes the cycle's payslips, opens the employee query window and, only
 * while payslip emails are switched on, emails each PDF. One request at a time: a click while one is on its way does nothing,
 * and the server refuses a cycle that is already dispatched. `onSettled` runs afterwards either way to reload the step, so
 * what it shows (and whether "Continue to Mark as Paid" is enabled) always comes from the saved state, also after a refresh.
 */
export function useDispatchPayslips(cycleId: string, onSettled: () => void) {
  const [isDispatching, setIsDispatching] = useState(false);
  const [dispatchError, setDispatchError] = useState<string | null>(null);
  const isInFlight = useRef(false);

  const dispatch = useCallback(async () => {
    if (isInFlight.current) return;
    isInFlight.current = true;
    setIsDispatching(true);
    setDispatchError(null);
    try {
      await clientApi.post(API.payroll.dispatchPayslips(cycleId));
    } catch (error: unknown) {
      // clientApi rejects with normaliseError's shape, whose `message` is the server's reason.
      setDispatchError((error as { message?: string })?.message ?? tr("Failed to dispatch payslips."));
    } finally {
      isInFlight.current = false;
      setIsDispatching(false);
      onSettled();
    }
  }, [cycleId, onSettled]);

  return { dispatch, isDispatching, dispatchError };
}
