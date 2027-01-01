"use client";

// What confirming the employee with these values would do, worked out by the server (payroll's own calculation and every rule that
// blocks it), shortly after the typing stops. An answer to older values is ignored. While something blocks it, coming back to this tab
// asks again: HR has usually just put it right on another page.

import { useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import type { ConfirmationPlan } from "@/types/confirmation";

const DELAY_MS = 400;

export interface ConfirmationInputs {
  effective_date: string;
  annual_ctc: string;
  salary_structure: string | null;
  /** Both or neither. */
  internship_start?: string;
  internship_end?: string;
}

/** `inputs` is null while there is nothing to calculate yet. */
export function useConfirmationPlan(employeeCode: string, inputs: ConfirmationInputs | null) {
  const inputsKey = inputs ? JSON.stringify(inputs) : "";
  const [answer, setAnswer] = useState<{ key: string; plan: ConfirmationPlan | null; error: string }>({ key: "", plan: null, error: "" });
  const [round, setRound] = useState(0);
  const latest = useRef("");
  const isBlocked = !!answer.plan && answer.plan.problems.length > 0;

  useEffect(() => {
    if (!isBlocked) return;
    const askAgain = () => setRound(current => current + 1);
    window.addEventListener("focus", askAgain);
    return () => window.removeEventListener("focus", askAgain);
  }, [isBlocked]);

  useEffect(() => {
    latest.current = inputsKey;
    if (!inputsKey) return;
    const timer = setTimeout(() => {
      clientApi.post<{ data: ConfirmationPlan }>(API.employees.confirmationPreview(employeeCode), JSON.parse(inputsKey))
        .then(response => { if (latest.current === inputsKey) setAnswer({ key: inputsKey, plan: response.data.data, error: "" }); })
        .catch((error: unknown) => {
          if (latest.current === inputsKey) setAnswer({ key: inputsKey, plan: null, error: parseApiError(error, "The salary could not be calculated.").message });
        });
    }, DELAY_MS);
    return () => clearTimeout(timer);
  }, [employeeCode, inputsKey, round]);

  const isCurrent = !!inputsKey && answer.key === inputsKey;
  return {
    plan: isCurrent ? answer.plan : null,
    error: isCurrent ? answer.error : "",
    isCalculating: !!inputsKey && !isCurrent,
  };
}
