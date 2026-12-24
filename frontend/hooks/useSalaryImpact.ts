"use client";

// What saving a salary would do (server preview, nothing is saved): the history as it will be and the payroll periods it
// touches. Asked again shortly after the inputs stop changing; a reply to an older input is ignored.

import { useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SalaryValues } from "@/types/salarySetup";
import type { ImpactChoices, SalaryImpact } from "@/types/salaryHistory";

const DELAY_MS = 400;

/** Drafts are recomputed and money owed is paid unless the reviewer unticks them. Undoing a committee approval and
 *  recovering money from an employee are never chosen for them. */
export function suggestedChoices(impact: SalaryImpact): ImpactChoices {
  return {
    recompute: impact.periods.filter(period => period.can_recompute && period.state === "draft").map(period => period.cycle_id),
    arrears: impact.periods.filter(period => Number(period.arrears_amount) > 0).map(period => period.cycle_id),
    arrearsMonth: impact.arrears_month ?? "",
  };
}

/** Net total of the ticked released periods, in paise-exact text for the server to confirm. */
export function arrearsTotal(impact: SalaryImpact, chosen: string[]): string {
  const paise = impact.periods
    .filter(period => chosen.includes(period.cycle_id))
    .reduce((sum, period) => sum + Math.round(Number(period.arrears_amount) * 100), 0);
  return (paise / 100).toFixed(2);
}

export function useSalaryImpact(employeeId: string, values: SalaryValues | null) {
  const key = values ? JSON.stringify({ employee: employeeId, ...values }) : "";
  const [reply, setReply] = useState<{ key: string; impact: SalaryImpact | null; error: string; needsHistorical: boolean } | null>(null);
  const [choices, setChoices] = useState<ImpactChoices>({ recompute: [], arrears: [], arrearsMonth: "" });
  const latest = useRef("");

  useEffect(() => {
    latest.current = key;
    if (!key) return;
    const timer = setTimeout(() => {
      clientApi.post<{ data: SalaryImpact }>(API.payroll.employeeSalaryImpact, JSON.parse(key))
        .then(response => {
          if (latest.current !== key) return;
          setChoices(suggestedChoices(response.data.data));
          setReply({ key, impact: response.data.data, error: "", needsHistorical: false });
        })
        .catch((err: unknown) => {
          if (latest.current !== key) return;
          const failure = err as { message?: string; data?: { requires_historical?: boolean } | null } | null;
          setReply({ key, impact: null, error: failure?.message ?? "", needsHistorical: !!failure?.data?.requires_historical });
        });
    }, DELAY_MS);
    return () => clearTimeout(timer);
  }, [key]);

  const isCurrent = !!key && reply?.key === key;
  return {
    impact: isCurrent ? reply.impact : null,
    error: isCurrent ? reply.error : "",
    needsHistorical: isCurrent && reply.needsHistorical,
    loading: !!key && !isCurrent,
    choices, setChoices,
  };
}
