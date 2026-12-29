"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useFetch } from "@/hooks/useFetch";
import MasterDataHint from "@/components/masterData/MasterDataHint";
import { API } from "@/lib/api/endpoints";
import type { BranchPayrollConfig, SalaryStructureListItem } from "@/types/payroll";
import CompanyCodePfCard from "./CompanyCodePfCard";
import CompanyCodeStructureCard from "./CompanyCodeStructureCard";

interface BranchOption { id: string; branch_name: string; branch_code: string; state_name: string; }
interface PagedResponse<T> { results: T[]; count: number; }

/** A company code departs from the company defaults when it has its own structure or any PF value of its own. */
function isCustom(config: BranchPayrollConfig | undefined): boolean {
  if (!config) return false;
  return Boolean(
    config.salary_structure || (config.pf_applicability && config.pf_applicability !== "inherit")
    || config.pf_employee_rate || config.pf_employer_rate || config.pf_contribution_basis || config.pf_wage_ceiling,
  );
}

export default function BranchConfigTab() {
  const t = useT();
  const { data: configs, loading: configLoading, refetch } = useFetch<BranchPayrollConfig[]>(API.payroll.branchConfig);
  const structureList = useFetch<SalaryStructureListItem[]>(API.payroll.structures);
  const branchList = useFetch<PagedResponse<BranchOption>>(API.branches.list);
  const [selectedBranchId, setSelectedBranchId] = useState<string | null>(null);

  const branches = branchList.data?.results ?? [];
  const loading = configLoading || branchList.loading;
  const configByBranch = new Map((configs ?? []).map(c => [c.branch, c]));
  const selectedBranch = branches.find(b => b.id === selectedBranchId) ?? null;
  const selectedConfig = selectedBranchId ? (configByBranch.get(selectedBranchId) ?? null) : null;

  return (
    <div className="flex flex-col lg:flex-row gap-4">
      <nav aria-label={t("All Company Codes")} className="w-full lg:w-60 shrink-0">
        <div className="bg-[var(--surface)] rounded-xl border border-[var(--outline-v)] overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--outline-v)]">
            <span className="font-semibold text-[13px] text-[var(--on-bg)]">{t("All Company Codes")}</span>
            <div className="text-[11px] text-[var(--outline)] mt-0.5">{t("Select to view or override PF")}</div>
          </div>
          {loading ? (
            <div className="px-4 py-6 text-center text-[var(--outline)] text-xs"><i className="ti ti-loader-2 animate-spin" aria-hidden /></div>
          ) : (
            <ul className="divide-y divide-[var(--outline-v)] max-h-[320px] lg:max-h-[560px] overflow-y-auto">
              {branches.map(b => {
                const custom = isCustom(configByBranch.get(b.id));
                const selected = selectedBranchId === b.id;
                return (
                  <li key={b.id}>
                    <button type="button" onClick={() => setSelectedBranchId(b.id)} aria-current={selected ? "true" : undefined}
                      className={`w-full text-left px-4 py-3 transition-colors ${selected ? "bg-[var(--primary-c)]" : "hover:bg-[var(--bg-mid)]"}`}>
                      <div className="flex items-center justify-between gap-2">
                        <div className="font-medium text-[13px] text-[var(--on-bg)] truncate">{b.branch_name}</div>
                        <span className={`shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded border ${custom
                          ? "text-[var(--primary)] border-[var(--primary)]"
                          : "text-[var(--on-variant)] border-[var(--outline-v)] bg-[var(--bg-mid)]"}`}>
                          {custom ? t("Custom") : t("Default")}
                        </span>
                      </div>
                      <div className="text-[10px] text-[var(--outline)] mt-0.5">{b.state_name}</div>
                    </button>
                  </li>
                );
              })}
              {branches.length === 0 && (
                <li className="px-4 py-6 text-center text-[var(--outline)] text-xs">{t("No Company Codes found")}</li>
              )}
            </ul>
          )}
        </div>
        <MasterDataHint kind="branch" count={branches.length} list={branchList} />
      </nav>

      <div className="flex-1 min-w-0">
        {!selectedBranch ? (
          <div className="bg-[var(--surface)] rounded-xl border border-[var(--outline-v)] px-6 py-12 text-center text-[var(--outline)]">
            <i className="ti ti-building text-3xl mb-2 block" aria-hidden />
            <div className="text-sm">{t("Select a Company Code to view its PF configuration")}</div>
            <div className="text-[11px] mt-1">{t("All Company Codes use standard defaults unless overridden")}</div>
          </div>
        ) : (
          <div className="bg-[var(--surface)] rounded-xl border border-[var(--outline-v)]">
            <div className="flex flex-wrap items-baseline gap-2 px-5 py-4 border-b border-[var(--outline-v)]">
              <h2 className="font-semibold text-[var(--on-bg)]">{selectedBranch.branch_name}</h2>
              <span className="text-[12px] text-[var(--outline)]">{selectedBranch.state_name}</span>
            </div>
            <div className="px-5 py-5 space-y-6">
              <CompanyCodeStructureCard key={`structure-${selectedBranch.id}-${selectedConfig?.updated_at ?? ""}`}
                branchId={selectedBranch.id} config={selectedConfig} structures={structureList.data ?? []} structureList={structureList} onSaved={refetch} />
              <CompanyCodePfCard key={`pf-${selectedBranch.id}`} branchId={selectedBranch.id}
                branchName={selectedBranch.branch_name} onSaved={refetch} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
