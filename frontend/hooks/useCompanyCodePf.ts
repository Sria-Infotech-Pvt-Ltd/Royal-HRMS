"use client";

import { useEffect, useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { CompanyCodePfConfig, FieldErrors, PfOverride } from "@/types/payrollCtc";

/** The override being edited, plus the date it takes effect and the reason (both sent with every save). */
export interface PfDraft extends PfOverride {
  effective_from: string;
  override_reason: string;
}

export const EMPTY_PF_OVERRIDE: PfOverride = {
  pf_applicability: "inherit",
  pf_employee_rate: null,
  pf_employer_rate: null,
  pf_contribution_basis: "",
  pf_wage_ceiling: null,
  employer_pf_in_ctc: null,
};

const OVERRIDE_KEYS = Object.keys(EMPTY_PF_OVERRIDE) as (keyof PfOverride)[];

/** "10.00" and "10" are the same rate: numbers are compared and shown in their shortest form. */
function shortNumber(value: string | null): string | null {
  return value === null || value === "" || Number.isNaN(Number(value)) ? value : String(Number(value));
}

function inForce(config: CompanyCodePfConfig | null): PfOverride {
  const override = { ...EMPTY_PF_OVERRIDE, ...(config?.override ?? {}) };
  return {
    ...override,
    pf_employee_rate: shortNumber(override.pf_employee_rate),
    pf_employer_rate: shortNumber(override.pf_employer_rate),
    pf_wage_ceiling: shortNumber(override.pf_wage_ceiling),
  };
}

function draftFrom(config: CompanyCodePfConfig | null): PfDraft {
  return { ...inForce(config), effective_from: "", override_reason: "" };
}

/** Whether the override values differ from the ones in force (the date and reason alone are not a change). */
export function overrideChanged(draft: PfDraft, config: CompanyCodePfConfig | null): boolean {
  const current = inForce(config);
  return OVERRIDE_KEYS.some(key => (draft[key] ?? null) !== (current[key] ?? null));
}

/** The same override values from a different date: moving the override in force (for example back to the start of the
 *  payroll being run) is a configuration change too. Without an override in force there is nothing to move. */
export function isRedated(draft: PfDraft, config: CompanyCodePfConfig | null): boolean {
  const inForceFrom = config?.override_effective_from ?? null;
  return inForceFrom !== null && draft.effective_from !== "" && draft.effective_from !== inForceFrom;
}

/** A configuration that departs from the statutory standard needs a reason (and a settings administrator). */
export function isExceptional(draft: PfOverride): boolean {
  const rateOff = [draft.pf_employee_rate, draft.pf_employer_rate].some(rate => rate !== null && Number(rate) !== 12);
  return draft.pf_applicability === "exempt" || rateOff || draft.pf_contribution_basis === "higher_wages"
    || draft.pf_wage_ceiling !== null;
}

interface SaveError { message?: string; status?: number; data?: { errors?: FieldErrors } }

/** Loads one company code's PF configuration and saves dated overrides / resets, keeping the backend's field errors.
 *  One request at a time: a second Save while one is running is ignored (no duplicate submits). */
export function useCompanyCodePf(branchId: string) {
  const url = API.payroll.companyCodePf(branchId);
  const { data: config, loading, error: loadError, refetch } = useFetch<CompanyCodePfConfig>(url);
  const [draft, setDraft] = useState<PfDraft>(() => draftFrom(null));
  const [errors, setErrors] = useState<FieldErrors>({});
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; isError: boolean } | null>(null);
  const inFlight = useRef(false);

  useEffect(() => { setDraft(draftFrom(config)); setErrors({}); }, [config]);

  function change<K extends keyof PfDraft>(key: K, value: PfDraft[K]) {
    setDraft(prev => ({ ...prev, [key]: value }));
    setErrors(prev => {
      if (!(key in prev)) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
  }

  /** Shows the backend's own message (success or refusal); `fallbackText` only when the response carries none. */
  async function submit(request: () => Promise<{ data?: { message?: string } }>, fallbackText: string): Promise<boolean> {
    if (inFlight.current) return false;
    inFlight.current = true;
    setSaving(true);
    setNotice(null);
    try {
      const response = await request();
      setErrors({});
      setNotice({ text: response.data?.message || fallbackText, isError: false });
      refetch();
      return true;
    } catch (err: unknown) {
      const failure = err as SaveError;
      setErrors(failure.data?.errors ?? {});
      setNotice({ text: failure.message ?? "", isError: true });
      return false;
    } finally {
      inFlight.current = false;
      setSaving(false);
    }
  }

  return {
    config, loading, loadError, draft, errors, saving, notice,
    dirty: overrideChanged(draft, config) || isRedated(draft, config),
    change,
    discard: () => { setDraft(draftFrom(config)); setErrors({}); setNotice(null); },
    save: (fallbackText: string) => submit(() => clientApi.put<{ message?: string }>(url, draft), fallbackText),
    reset: (effectiveFrom: string, reason: string, fallbackText: string) => submit(
      () => clientApi.post<{ message?: string }>(
        API.payroll.companyCodePfReset(branchId), { effective_from: effectiveFrom, override_reason: reason },
      ),
      fallbackText,
    ),
  };
}

/** The first message for a field (the backend sends a string, or a list for serializer errors). */
export function fieldError(errors: FieldErrors, key: string): string | null {
  const value = errors[key];
  if (Array.isArray(value)) return value[0] ?? null;
  return value ?? null;
}
