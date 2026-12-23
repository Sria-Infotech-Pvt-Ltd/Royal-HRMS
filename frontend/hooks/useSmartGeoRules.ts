"use client";

// Settings -> Smart Geo Rules: the rule list, the push status, and saving changes. Any Smart Geo manager can read; the server lets only
// an all-branches manager save, and answers 403 with its own message, which the screen shows.
import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoPushStatus, SmartGeoRuleChanges, SmartGeoRuleList } from "@/types/smartGeoRules";

type NormalisedError = { message?: string; status?: number };

export type SaveRulesResult = { isSaved: true } | { isSaved: false; message: string; isRefused: boolean };

export function useSmartGeoRules() {
  const t = useT();
  const { showToast } = useToast();
  const rules = useFetch<SmartGeoRuleList>(API.smartGeo.rules);
  const push = useFetch<SmartGeoPushStatus>(API.smartGeo.pushStatus);
  const [isSaving, setIsSaving] = useState(false);
  const refetchRules = rules.refetch;
  const refetchPush = push.refetch;

  const save = useCallback(async (changes: SmartGeoRuleChanges): Promise<SaveRulesResult> => {
    setIsSaving(true);
    try {
      await clientApi.put(API.smartGeo.rules, { rules: changes });
      showToast(t("Smart Geo rules saved."), "success");
      refetchRules();
      refetchPush();
      return { isSaved: true };
    } catch (err: unknown) {
      const failure = err as NormalisedError;
      return { isSaved: false, message: failure?.message ?? t("Could not save the rules. Please try again."), isRefused: failure?.status === 403 };
    } finally {
      setIsSaving(false);
    }
  }, [refetchRules, refetchPush, showToast, t]);

  return { rules: rules.data?.rules ?? [], loading: rules.loading, error: rules.error, status: rules.status, pushStatus: push.data, isSaving, save };
}
