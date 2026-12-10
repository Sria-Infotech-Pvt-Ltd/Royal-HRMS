"use client";

// Approve / Reject on a Separation row of Team Approvals. These buttons used to only open the separation's own page, so a
// click on ✓ looked like it did nothing. Now they decide the stage that is waiting on this person (Manager, Branch Admin or
// HR), the same decision and dialog as that page, without leaving the list. The server checks everything again.
import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import DecisionModal from "@/app/dashboard/separation/_components/DecisionModal";
import type { SeparationRequest } from "@/types/separation";

export interface SeparationDecisionTarget {
  request: SeparationRequest;
  stageId: string;
  action: "approve" | "reject";
}

/** The stage this person may decide now (the server marks it can_action), or null when none is theirs. */
export function actionableStageId(request: SeparationRequest): string | null {
  const stage = [...request.approval_stages].sort((a, b) => a.sequence - b.sequence).find(candidate => candidate.can_action);
  return stage?.id ?? null;
}

function errorMessageOf(err: unknown): string | undefined {
  const failure = err as { response?: { data?: { message?: string } }; message?: string };   // clientApi rejects with this shape
  return failure?.response?.data?.message ?? failure?.message;
}

interface SeparationStageDecisionProps {
  target: SeparationDecisionTarget;
  onClose: () => void;
  /** Called after the server accepted the decision, to reload the list. */
  onDecided: () => void;
}

export default function SeparationStageDecision({ target, onClose, onDecided }: SeparationStageDecisionProps) {
  const t = useT();
  const { showToast } = useToast();
  const [isSaving, setIsSaving] = useState(false);

  async function decide(remarks: string) {
    setIsSaving(true);
    try {
      await clientApi.post(API.separation.stageAction(target.request.id, target.stageId), { action: target.action, remarks });
      showToast(target.action === "approve" ? t("Stage approved.") : t("Stage rejected."), "success");
      onDecided();
      onClose();
    } catch (err: unknown) {
      showToast(errorMessageOf(err) ?? t("Failed to submit the decision."), "error");
      setIsSaving(false);
    }
  }

  return (
    <DecisionModal
      action={target.action}
      employeeName={target.request.employee_name}
      saving={isSaving}
      onClose={onClose}
      onConfirm={decide}
    />
  );
}
