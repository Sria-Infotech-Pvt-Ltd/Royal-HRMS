"use client";

// Settings > Payroll Configuration > "Basic Pay Editor Fields": the pay lines the employee CTC screens show. Hiding a line
// changes what is shown only; the engine's figures and totals still include it.

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { DEFAULT_VISIBLE_PAY_LINE_CODES } from "@/lib/payBreakup";
import type { PayrollSettings } from "@/types/payroll";

export function useVisiblePayLines(): readonly string[] {
  const { data } = useFetch<PayrollSettings>(API.payroll.settings);
  return data?.basic_pay_visible_lines ?? DEFAULT_VISIBLE_PAY_LINE_CODES;
}
