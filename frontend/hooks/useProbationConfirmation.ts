"use client";

// "Confirmation · Probation completed" in the Perform an action modal: its choices, the live plan, the document previews, the summary
// step and the final apply. The request key is made once per opened dialog, so pressing the button twice confirms the employee once.

import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { newRequestKey } from "@/lib/requestKey";
import { openPdf } from "@/lib/openPdf";
import { performActionToday } from "@/lib/performAction";
import { useFetch } from "@/hooks/useFetch";
import { useConfirmationPlan, type ConfirmationInputs } from "@/hooks/useConfirmationPlan";
import type { ConfirmationDetails, ConfirmationDocument } from "@/types/confirmation";

interface Args {
  employeeCode: string;
  annualCtc: string;
  effectiveFrom: string;
  /** False for every other action and reason: nothing is fetched then. */
  isActive: boolean;
}

export function useProbationConfirmation({ employeeCode, annualCtc, effectiveFrom, isActive }: Args) {
  const details = useFetch<ConfirmationDetails>(isActive ? API.employees.confirmation(employeeCode) : null);
  const [requestKey] = useState(newRequestKey);
  const [chosenStructure, setStructure] = useState("");
  const [typedStart, setInternshipStart] = useState<string | null>(null);
  const [internshipEnd, setInternshipEnd] = useState("");
  const [isReviewing, setReviewing] = useState(false);
  const [wantsToWait, setWait] = useState(false);   // Apply means now, also for a later date, unless HR chooses to wait for it
  const [openingDocument, setOpening] = useState<ConfirmationDocument | null>(null);

  const structureId = chosenStructure || details.data?.default_structure || "";
  const canApply = details.data?.can_apply === true && !details.data.is_confirmed;
  const hasAmount = Number.isFinite(Number(annualCtc)) && Number(annualCtc) > 0;
  const needsInternshipDates = details.data?.needs_internship_dates === true;
  const internshipStart = typedStart ?? details.data?.date_of_joining ?? "";
  const internship = needsInternshipDates && internshipStart && internshipEnd ? { internship_start: internshipStart, internship_end: internshipEnd } : {};
  const inputs: ConfirmationInputs | null = isActive && canApply && hasAmount && effectiveFrom
    ? { effective_date: effectiveFrom, annual_ctc: annualCtc, salary_structure: structureId || null, ...internship } : null;
  const isLater = effectiveFrom > performActionToday();
  const isWaiting = isLater && wantsToWait;
  const { plan, error, isCalculating } = useConfirmationPlan(employeeCode, inputs);

  async function previewDocument(kind: ConfirmationDocument, fallback: string): Promise<string> {
    if (!inputs) return "";
    setOpening(kind);
    try { return await openPdf(API.employees.confirmationDocument(employeeCode, kind), fallback, { ...inputs }); } finally { setOpening(null); }
  }

  /** Throws the API error so the modal shows its message. Resolves with the server's own sentence, which names the new employee ID. */
  async function apply(): Promise<string> {
    const response = await clientApi.post<{ message?: string }>(API.employees.confirm(employeeCode), {
      ...inputs, reason: "probation_completed", designation: details.data?.designation ?? "", request_key: requestKey, apply_now: !isWaiting,
    });
    return response.data.message ?? "";
  }

  return {
    isActive, details: details.data, isLoading: isActive && details.loading, loadError: details.error,
    structureId, setStructure, needsInternshipDates, internshipStart, setInternshipStart, internshipEnd, setInternshipEnd, plan, planError: error, isCalculating,
    isReady: !!plan && plan.problems.length === 0,
    isReviewing: isActive && isReviewing, setReviewing, isLater, isWaiting, setWait, openingDocument, previewDocument, apply,
  };
}

export type ProbationConfirmation = ReturnType<typeof useProbationConfirmation>;
