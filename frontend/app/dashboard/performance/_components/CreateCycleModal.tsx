"use client";

// A new review cycle is saved as a draft; the eligibility preview opens next, and launching from there creates the
// appraisals. Nothing reaches employees until the cycle is launched.

import Modal from "@/components/Modal";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import { useCreateCycle } from "@/hooks/useCreateCycle";
import { useT } from "@/hooks/useI18n";
import { isCycleFormReady } from "@/lib/appraisalCycleForm";
import type { ApiCycle } from "@/types/performanceHub";
import CycleEligibilityFields from "./CycleEligibilityFields";
import CycleFormFields from "./CycleFormFields";

interface Props {
  branches: { id: number; branch_name: string }[];
  branchList: MasterListState;
  departmentSuggestions: string[];
  onClose: () => void;
  onCreated: (cycle: ApiCycle) => void;
}

export default function CreateCycleModal({ branches, branchList, departmentSuggestions, onClose, onCreated }: Props) {
  const t = useT();
  const cycle = useCreateCycle();
  const create = async () => {
    const saved = await cycle.save();
    if (saved) onCreated(saved);
  };

  return (
    <Modal
      title={<h2 className="modal-title">{t("New review cycle")}</h2>}
      onClose={onClose} size="lg" closeDisabled={cycle.isSaving} scrollBody
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={cycle.isSaving}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={create} disabled={cycle.isSaving || !isCycleFormReady(cycle.form)}>
            {cycle.isSaving ? t("Creating…") : t("Save draft and preview")}
          </button>
        </>
      }
    >
      {cycle.error && <div className="alert alert-error mb-16" role="alert">{cycle.error}</div>}
      <CycleFormFields form={cycle.form} templates={cycle.templates} templateList={cycle.templateList} onChange={cycle.update} />
      <CycleEligibilityFields form={cycle.form} branches={branches} branchList={branchList} departmentSuggestions={departmentSuggestions} onChange={cycle.update} />
    </Modal>
  );
}
