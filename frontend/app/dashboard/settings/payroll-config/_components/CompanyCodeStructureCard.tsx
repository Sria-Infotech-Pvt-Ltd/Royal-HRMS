"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import MasterDataHint, { type MasterListState } from "@/components/masterData/MasterDataHint";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { BranchPayrollConfig, SalaryStructureListItem } from "@/types/payroll";

interface Props {
  branchId: string;
  config: BranchPayrollConfig | null;
  structures: SalaryStructureListItem[];
  structureList: MasterListState;
  onSaved: () => void;
}

/** Which salary structure the company code's employees use when their own CTC record names none. */
export default function CompanyCodeStructureCard({ branchId, config, structures, structureList, onSaved }: Props) {
  const t = useT();
  const [structureId, setStructureId] = useState<string>(config?.salary_structure ?? "");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ text: string; isError: boolean } | null>(null);
  const activeStructures = structures.filter(structure => structure.is_active);
  const changed = structureId !== (config?.salary_structure ?? "");

  async function save() {
    if (saving) return;
    setSaving(true);
    setMsg(null);
    const body = { salary_structure: structureId || null };
    try {
      if (config) await clientApi.put(API.payroll.branchConfigDetail(config.id), body);
      else await clientApi.post(API.payroll.branchConfig, { branch: branchId, ...body });
      setMsg({ text: t("Salary structure saved."), isError: false });
      onSaved();
    } catch (err: unknown) {
      setMsg({ text: (err as { message?: string })?.message || t("Failed to save."), isError: true });
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="structure-card-title" className="space-y-2">
      <h3 id="structure-card-title" className="text-[12px] font-bold text-[var(--on-variant)] uppercase tracking-wider">{t("Salary Structure")}</h3>
      <label htmlFor="company-code-structure" className="field-label">{t("Structure Override")}</label>
      <div className="flex flex-wrap items-center gap-2">
        <select id="company-code-structure" value={structureId} onChange={e => setStructureId(e.target.value)}
          className="field-select w-full max-w-xs" disabled={saving}>
          <option value="">{t("— Use company default —")}</option>
          {activeStructures.map(s => (
            <option key={s.id} value={s.id}>{s.name}{s.is_default ? ` ${t("(Default)")}` : ""}</option>
          ))}
        </select>
        <button type="button" className="btn-outline btn-sm" onClick={save} disabled={!changed || saving}>
          {saving ? t("Saving…") : t("Save")}
        </button>
      </div>
      <MasterDataHint kind="salaryStructure" count={activeStructures.length} list={structureList} />
      <p className="text-[11px] text-[var(--outline)]">{t("Leave blank to use the company default structure")}</p>
      {msg && (
        <p role={msg.isError ? "alert" : "status"} className={`text-[12px] font-medium ${msg.isError ? "text-[var(--error)]" : "text-[var(--success)]"}`}>
          {msg.text}
        </p>
      )}
    </section>
  );
}
