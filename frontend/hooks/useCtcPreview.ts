"use client";

import { useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { EarningOverrides } from "@/lib/payBreakup";
import type { CtcPreview } from "@/types/payrollCtc";

interface PreviewInput {
  employeeId: string;
  annualCtc: string;
  annualVariablePay: string;
  effectiveFrom: string;
  structureId: string;
  /** Component amounts typed over for this employee (EmployeeSalaryConfig.earnings_override). */
  overrides?: EarningOverrides;
}

const DELAY_MS = 400;

/** The CTC breakdown calculated by the backend payroll engine (the same calculation the payroll run uses), refreshed
 *  shortly after the inputs stop changing. Nothing is calculated in the browser; a reply to an older input is ignored. */
export function useCtcPreview({ employeeId, annualCtc, annualVariablePay, effectiveFrom, structureId, overrides }: PreviewInput) {
  // Compared by content: a new object with the same overrides must not ask the server again.
  const overridesKey = JSON.stringify(overrides ?? {});
  const [preview, setPreview] = useState<CtcPreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);

  useEffect(() => {
    const amount = Number(annualCtc);
    if (!annualCtc.trim() || !Number.isFinite(amount) || amount <= 0) {
      setPreview(null);
      setError(null);
      setLoading(false);
      return;
    }
    const request = ++latest.current;
    setLoading(true);
    const timer = setTimeout(() => {
      clientApi.post<{ data: CtcPreview }>(API.payroll.salaryPreview, {
        employee: employeeId,
        annual_ctc: annualCtc,
        annual_variable_pay: annualVariablePay || "0",
        ...(effectiveFrom ? { effective_from: effectiveFrom } : {}),
        ...(structureId ? { salary_structure: structureId } : {}),
        ...(overridesKey !== "{}" ? { earnings_override: JSON.parse(overridesKey) as EarningOverrides } : {}),
      })
        .then(response => {
          if (request !== latest.current) return;
          setPreview(response.data.data);
          setError(null);
        })
        .catch((err: unknown) => {
          if (request !== latest.current) return;
          setPreview(null);
          setError((err as { message?: string })?.message ?? null);
        })
        .finally(() => { if (request === latest.current) setLoading(false); });
    }, DELAY_MS);
    return () => clearTimeout(timer);
  }, [employeeId, annualCtc, annualVariablePay, effectiveFrom, structureId, overridesKey]);

  return { preview, loading, error };
}
