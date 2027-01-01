"use client";

import { useCallback } from "react";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { tr } from "@/lib/i18n/tr";
import { familyNominationProblem } from "@/app/onboarding/_components/nominationRules";
import type { FamilyEntry, NomineeEntry } from "@/app/onboarding/_components/familyNominationTypes";

export interface FamilyNomination { family: FamilyEntry[]; nominees: NomineeEntry[] }

export type FamilyNominationResult = { saved: FamilyNomination; problem: null } | { saved: null; problem: string };

/**
 * Saves the whole Family & nomination section in one request, so the server checks the 100% rule on exactly what it stores and a
 * refused save changes nothing. `url` is one of the two family-nomination paths in lib/api/endpoints.ts: one's own, or an employee's.
 */
export function useFamilyNominationSave(url: string) {
  return useCallback(async (family: FamilyEntry[], nominees: NomineeEntry[]): Promise<FamilyNominationResult> => {
    const problem = familyNominationProblem(family, nominees);
    if (problem) return { saved: null, problem };
    try {
      const { data } = await clientApi.put<{ data: FamilyNomination }>(url, {
        family: family.map(entry => ({ ...entry, name: entry.name.trim(), date_of_birth: entry.date_of_birth || null })),
        nominees: nominees.map(entry => ({ ...entry, share_percentage: entry.share_percentage || "0" })),
      });
      return { saved: data.data, problem: null };
    } catch (err: unknown) {
      return { saved: null, problem: parseApiError(err, tr("Failed to save family & nomination details.")).message };
    }
  }, [url]);
}
