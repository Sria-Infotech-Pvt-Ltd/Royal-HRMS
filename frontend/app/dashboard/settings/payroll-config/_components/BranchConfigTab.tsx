"use client";

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import PayslipComponentsPicker from "./PayslipComponentsPicker";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import {
  EARNED_ROUNDING_LABELS, PF_WAGES_ON_LABELS, PRORATION_METHOD_LABELS, SALARY_DAYS_BASIS_LABELS, SALARY_WEEKDAYS,
  type BranchPayrollConfig, type EarnedRounding, type PayrollSettings, type PfWagesOn, type ProrationMethod, type SalaryDaysBasis,
  type SalaryStructureListItem, type SalaryWeekday,
} from "@/types/payroll";

interface BranchOption { id: string; branch_name: string; branch_code: string; state_name: string; }
interface PagedResponse<T> { results: T[]; count: number; }

const PF_DEFAULTS = { rate: "12", ceiling: "15,000" };

export default function BranchConfigTab() {
  const { data: configs, loading: configLoading, refetch } = useFetch<BranchPayrollConfig[]>(API.payroll.branchConfig);
  const { data: structures } = useFetch<SalaryStructureListItem[]>(API.payroll.structures);
  const { data: branchPage, loading: branchLoading } = useFetch<PagedResponse<BranchOption>>(API.branches.list);
  // Payslip components: the list and the company default.
  const { data: payrollSettings } = useFetch<PayrollSettings>(API.payroll.settings);
  const user = useCurrentUser();

  const branches = branchPage?.results ?? [];
  const loading = configLoading || branchLoading;

  const [selectedBranchId, setSelectedBranchId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [draft, setDraft] = useState<Partial<BranchPayrollConfig>>({});
  // Server notice after a Salary Days Basis change: open runs that need Recompute (stays until dismissed).
  const [notice, setNotice] = useState<string | null>(null);

  const configByBranch = new Map((configs ?? []).map(c => [c.branch, c]));
  const selectedBranch = branches.find(b => b.id === selectedBranchId) ?? null;
  const existingConfig = selectedBranchId ? (configByBranch.get(selectedBranchId) ?? null) : null;
  const current: Partial<BranchPayrollConfig> = { ...existingConfig, ...draft };
  const hasChanges = Object.keys(draft).length > 0;
  // Payslip components: a Branch Admin may change them for their own branch only (server-checked too).
  const branchLimited = !!user?.can_manage_branch && !user?.is_superuser;
  const ownBranch = !!selectedBranch && !!user?.branch
    && user.branch.trim().toLowerCase() === selectedBranch.branch_name.trim().toLowerCase();
  const canEditComponents = !branchLimited || ownBranch;
  const companyHidden = payrollSettings?.payslip_hidden ?? [];
  const branchHidden = current.payslip_hidden ?? null;

  function set<K extends keyof BranchPayrollConfig>(key: K, value: BranchPayrollConfig[K]) {
    setDraft(prev => ({ ...prev, [key]: value }));
  }

  function selectBranch(branchId: string) {
    setSelectedBranchId(branchId);
    setDraft({});
    setNotice(null);
  }

  function showRecomputeNotice(res: { data?: { message?: string; data?: { recompute_cycles?: unknown[] } } }) {
    if (res?.data?.data?.recompute_cycles?.length) setNotice(res.data.message ?? null);
  }

  function flash(text: string) {
    setMsg(text);
    setTimeout(() => setMsg(null), 3000);
  }

  async function saveConfig() {
    if (!selectedBranchId) return;
    setSaving(true);
    try {
      const res = existingConfig
        ? await clientApi.put(API.payroll.branchConfigDetail(existingConfig.id), draft)
        : await clientApi.post(API.payroll.branchConfig, { branch: selectedBranchId, ...draft });
      showRecomputeNotice(res);
      setDraft({});
      refetch();
      flash("Branch config saved.");
    } catch {
      flash("Failed to save.");
    } finally {
      setSaving(false);
    }
  }

  async function removeConfig() {
    if (!existingConfig) return;
    setSaving(true);
    try {
      showRecomputeNotice(await clientApi.delete(API.payroll.branchConfigDetail(existingConfig.id)));
      setDraft({});
      refetch();
      flash("Override removed — branch will use system defaults.");
    } catch {
      flash("Failed to remove override.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex gap-4">
      {/* Branch list — shows ALL branches */}
      <div className="w-60 shrink-0">
        <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
          <div className="px-4 py-3 border-b border-gray-100">
            <span className="font-semibold text-[13px] text-gray-900">All Branches</span>
            <div className="text-[11px] text-gray-400 mt-0.5">Select to view or override PF</div>
          </div>
          {loading ? (
            <div className="px-4 py-6 text-center text-gray-400 text-xs"><i className="ti ti-loader-2 animate-spin" /></div>
          ) : (
            <div className="divide-y divide-gray-100 max-h-[480px] overflow-y-auto">
              {branches.map(b => {
                const hasOverride = configByBranch.has(b.id);
                return (
                  <button
                    key={b.id}
                    onClick={() => selectBranch(b.id)}
                    className={`w-full text-left px-4 py-3 transition-colors ${selectedBranchId === b.id ? "bg-blue-50" : "hover:bg-gray-50"}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="font-medium text-[13px] text-gray-900 truncate">{b.branch_name}</div>
                      {hasOverride
                        ? <span className="shrink-0 text-[10px] font-semibold text-blue-700 bg-blue-50 border border-blue-100 px-1.5 py-0.5 rounded">Custom</span>
                        : <span className="shrink-0 text-[10px] font-semibold text-gray-400 bg-gray-100 px-1.5 py-0.5 rounded">Default</span>
                      }
                    </div>
                    <div className="text-[10px] text-gray-400 mt-0.5">{b.state_name}</div>
                  </button>
                );
              })}
              {branches.length === 0 && (
                <div className="px-4 py-6 text-center text-gray-400 text-xs">No branches found</div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Config panel */}
      <div className="flex-1">
        {msg && (
          <div className={`mb-3 px-4 py-2.5 rounded-lg text-sm font-medium ${msg.startsWith("Failed") ? "bg-red-50 text-red-700" : "bg-green-50 text-green-700"}`}>
            {msg}
          </div>
        )}

        {notice && (
          <div className="alert alert-warn mb-3" style={{ alignItems: "flex-start", textAlign: "left" }}>
            <i className="ti ti-refresh-alert" />
            <span style={{ flex: 1 }}>{notice}</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setNotice(null)}>Dismiss</button>
          </div>
        )}

        {!selectedBranch ? (
          <div className="bg-white rounded-xl border border-gray-200 px-6 py-12 text-center text-gray-400">
            <i className="ti ti-building text-3xl mb-2 block" />
            <div className="text-sm">Select a branch to view its PF configuration</div>
            <div className="text-[11px] mt-1">All branches use standard defaults unless overridden</div>
          </div>
        ) : (
          <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
            <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
              <div>
                <span className="font-semibold text-gray-900">{selectedBranch.branch_name}</span>
                <span className="ml-2 text-[12px] text-gray-400">{selectedBranch.state_name}</span>
                {!existingConfig && (
                  <span className="ml-2 text-[11px] font-semibold text-emerald-700 bg-emerald-50 border border-emerald-100 px-2 py-0.5 rounded">
                    Using system defaults
                  </span>
                )}
                {existingConfig && (
                  <span className="ml-2 text-[11px] font-semibold text-blue-700 bg-blue-50 border border-blue-100 px-2 py-0.5 rounded">
                    Custom override active
                  </span>
                )}
              </div>
              <div className="flex gap-2">
                {existingConfig && !hasChanges && (
                  <button
                    onClick={removeConfig}
                    disabled={saving}
                    className="px-3 py-1.5 text-[12px] font-medium text-red-600 border border-red-200 rounded-lg hover:bg-red-50 disabled:opacity-50"
                  >
                    Remove Override
                  </button>
                )}
                {hasChanges && (
                  <>
                    <button
                      onClick={() => setDraft({})}
                      className="px-3 py-1.5 text-[12px] font-medium text-gray-600 border border-gray-200 rounded-lg hover:bg-gray-100"
                    >
                      Discard
                    </button>
                    <button
                      onClick={saveConfig}
                      disabled={saving}
                      className="flex items-center gap-2 px-4 py-2 text-sm font-semibold bg-blue-800 text-white rounded-lg hover:bg-blue-900 disabled:opacity-50"
                    >
                      {saving ? "Saving…" : <><i className="ti ti-device-floppy text-sm" /> Save Override</>}
                    </button>
                  </>
                )}
              </div>
            </div>

            <div className="px-5 py-5 space-y-5">
              {/* Defaults notice — shown for all branches */}
              {!existingConfig && (
                <div className="flex items-start gap-3 px-4 py-3 bg-emerald-50 border border-emerald-100 rounded-xl text-[12px] text-emerald-800">
                  <i className="ti ti-info-circle mt-0.5 shrink-0" />
                  <span>
                    This branch uses <strong>system defaults</strong> — PF at {PF_DEFAULTS.rate}% employee / {PF_DEFAULTS.rate}% employer on basic salary up to ₹{PF_DEFAULTS.ceiling}.
                    Override below only if this branch has non-standard PF rules (e.g. PF-exempt establishment).
                  </span>
                </div>
              )}

              {/* Salary structure override */}
              <div>
                <div className="text-[12px] font-bold text-gray-500 uppercase tracking-wider mb-3">Salary Structure</div>
                <div>
                  <label className="block text-[12px] font-semibold text-gray-700 mb-1">Structure Override</label>
                  <div className="text-[11px] text-gray-400 mb-2">Leave blank to use the company default structure</div>
                  <select
                    value={current.salary_structure ?? ""}
                    onChange={e => set("salary_structure", e.target.value || null as unknown as string)}
                    className="w-full max-w-xs rounded-lg border border-gray-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-300"
                  >
                    <option value="">— Use company default —</option>
                    {(structures ?? []).filter(s => s.is_active).map(s => (
                      <option key={s.id} value={s.id}>{s.name}{s.is_default ? " (Default)" : ""}</option>
                    ))}
                  </select>
                </div>
              </div>

              {/* PF config */}
              <div>
                <div className="text-[12px] font-bold text-gray-500 uppercase tracking-wider mb-3">
                  Provident Fund (PF)
                  {!existingConfig && <span className="ml-2 normal-case font-normal text-gray-400">— defaults shown, edit to override</span>}
                </div>

                <div className="flex items-center justify-between mb-3 py-2 px-3 bg-gray-50 rounded-lg">
                  <div>
                    <span className="text-[13px] font-medium text-gray-800">PF Applicable</span>
                    {!existingConfig && <span className="ml-2 text-[11px] text-gray-400">(default: yes)</span>}
                  </div>
                  <button
                    onClick={() => set("pf_applicable", !(current.pf_applicable ?? true))}
                    className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${current.pf_applicable ?? true ? "bg-blue-800" : "bg-gray-200"}`}
                  >
                    <span className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow transition-transform ${current.pf_applicable ?? true ? "translate-x-4" : "translate-x-0.5"}`} />
                  </button>
                </div>

                {(current.pf_applicable ?? true) && (
                  <div className="grid grid-cols-3 gap-3">
                    <NumField
                      label="Employee Rate (%)"
                      placeholder="Default: 12"
                      value={String(current.pf_employee_rate ?? "")}
                      onChange={v => set("pf_employee_rate", v)}
                    />
                    <NumField
                      label="Employer Rate (%)"
                      placeholder="Default: 12"
                      value={String(current.pf_employer_rate ?? "")}
                      onChange={v => set("pf_employer_rate", v)}
                    />
                    <NumField
                      label="Wage Ceiling (₹)"
                      placeholder="Default: 15000"
                      value={String(current.pf_wage_ceiling ?? "")}
                      onChange={v => set("pf_wage_ceiling", v)}
                    />
                  </div>
                )}
                {(current.pf_applicable ?? true) && (
                  <div className="grid grid-cols-2 gap-3 mt-3">
                    <div>
                      <label className="text-[12px]" style={{ color: "var(--on-variant)" }}>PF calculated on</label>
                      <select className="field-input" aria-label="PF wages" value={current.pf_wages_on ?? "monthly"}
                        onChange={e => set("pf_wages_on", e.target.value as PfWagesOn)}>
                        {(Object.keys(PF_WAGES_ON_LABELS) as PfWagesOn[]).map(k => (
                          <option key={k} value={k}>{PF_WAGES_ON_LABELS[k]}{k === "monthly" ? " (default)" : ""}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="text-[12px]" style={{ color: "var(--on-variant)" }}>Rounding of PF amounts</label>
                      <select className="field-input" aria-label="PF rounding" value={current.pf_rounding ?? "none"}
                        onChange={e => set("pf_rounding", e.target.value as EarnedRounding)}>
                        {(Object.keys(EARNED_ROUNDING_LABELS) as EarnedRounding[]).map(k => (
                          <option key={k} value={k}>{EARNED_ROUNDING_LABELS[k]}{k === "none" ? " (default)" : ""}</option>
                        ))}
                      </select>
                    </div>
                    <div className="col-span-2 text-[11px]" style={{ color: "var(--on-variant)" }}>
                      <strong>Monthly wages</strong> (current method): PF on the monthly Basic, up to the wage ceiling.
                      {" "}<strong>Earned wages</strong>: PF on the Basic earned for the pay days (after LOP / days not
                      employed), up to the same ceiling. Employee and employer rates and each employee&apos;s PF
                      applicability are unchanged. Confirm with your PF consultant before changing.
                    </div>
                  </div>
                )}
              </div>

              {/* Salary Days Basis: divisor of the per-day salary used for LOP */}
              <div className="flex flex-col gap-2 pt-3 border-t border-[var(--outline-v)]">
                <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>Salary Days Basis</div>
                <div style={{ maxWidth: 320 }}>
                  <select className="field-input" value={current.salary_days_basis ?? "working_days"}
                    onChange={e => {
                      const basis = e.target.value as SalaryDaysBasis;
                      set("salary_days_basis", basis);
                      // Excluded weekdays belong to Calendar days only.
                      if (basis !== "calendar_days" && (current.salary_excluded_weekdays ?? []).length) {
                        set("salary_excluded_weekdays", []);
                      }
                    }}>
                    {(Object.keys(SALARY_DAYS_BASIS_LABELS) as SalaryDaysBasis[]).map(k => (
                      <option key={k} value={k}>{SALARY_DAYS_BASIS_LABELS[k]}{k === "working_days" ? " (default)" : ""}</option>
                    ))}
                  </select>
                </div>
                {current.salary_days_basis === "calendar_days" && (
                  <div className="flex flex-col gap-1 mt-1">
                    <div className="text-[13px] font-medium" style={{ color: "var(--on-bg)" }}>
                      Weekdays excluded from salary days (non-payable)
                    </div>
                    <div className="flex flex-wrap gap-x-4 gap-y-1">
                      {SALARY_WEEKDAYS.map(day => {
                        const chosen = current.salary_excluded_weekdays ?? [];
                        const on = chosen.includes(day);
                        return (
                          <label key={day} className="flex items-center gap-1.5 text-[13px]" style={{ color: "var(--on-bg)" }}>
                            <input type="checkbox" checked={on}
                              disabled={!on && chosen.length >= SALARY_WEEKDAYS.length - 1}
                              onChange={e => set("salary_excluded_weekdays", SALARY_WEEKDAYS.filter(d =>
                                d === day ? e.target.checked : chosen.includes(d)) as SalaryWeekday[])} />
                            {day[0].toUpperCase() + day.slice(1)}
                          </label>
                        );
                      })}
                    </div>
                    <div className="text-[11px]" style={{ color: "var(--on-variant)" }}>
                      Leave empty to count every calendar day (current method). Ticked weekdays are left out of the
                      salary days of each payroll period and are not paid or deducted as LOP; every other day,
                      including paid weekly offs and holidays, stays paid. Example — Sunday ticked: November 2026 =
                      30 − 5 Sundays = 25 salary days. Weekly-off assignments and attendance are not changed.
                    </div>
                  </div>
                )}
                <label className="flex items-center gap-2 text-[13px] mt-1" style={{ color: "var(--on-bg)" }}>
                  <input type="checkbox" checked={current.lop_deduction_enabled ?? true}
                    onChange={e => set("lop_deduction_enabled", e.target.checked)} />
                  Deduct LOP from salary
                </label>
                <div className="text-[11px]" style={{ color: "var(--on-variant)" }}>
                  When off, absences, unpaid leave, half days and late-mark LOP are still recorded and shown on the payslip,
                  but no salary is deducted for them. Pay for days before joining / after the last working day is never
                  included either way.
                </div>
                <div className="text-[11px]" style={{ color: "var(--on-variant)" }}>
                  LOP per day = monthly salary ÷ salary days. <strong>Working days</strong>: the employee&apos;s working
                  days in the payroll cycle from attendance (current method). <strong>Calendar days</strong>: all days from
                  the cycle start to end date (28–31 for a calendar month). <strong>Fixed 30 days</strong>: always 30.
                  {" "}<strong>Scheduled working days</strong>: the cycle&apos;s days less the employee&apos;s weekly offs
                  from the weekly-off policy (holidays stay paid inside it); missing attendance never reduces it and is
                  shown as unverified until resolved.
                  Employees without LOP get their full monthly salary under every option. Applies to payroll computed or
                  recomputed after saving; paid and closed payroll never changes.
                </div>
              </div>

              {/* Salary proration: gross-based LOP (default) or component-wise earned salary */}
              <div className="flex flex-col gap-2 pt-3 border-t border-[var(--outline-v)]">
                <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>Salary Proration</div>
                <div style={{ maxWidth: 320 }}>
                  <select className="field-input" aria-label="Salary proration method" value={current.proration_method ?? "gross_lop"}
                    onChange={e => set("proration_method", e.target.value as ProrationMethod)}>
                    {(Object.keys(PRORATION_METHOD_LABELS) as ProrationMethod[]).map(k => (
                      <option key={k} value={k}>{PRORATION_METHOD_LABELS[k]}{k === "gross_lop" ? " (default)" : ""}</option>
                    ))}
                  </select>
                </div>
                {(current.proration_method ?? "gross_lop") === "component_earned" && (
                  <div style={{ maxWidth: 320 }}>
                    <label className="text-[12px]" style={{ color: "var(--on-variant)" }}>Rounding of each earned component</label>
                    <select className="field-input" aria-label="Earned component rounding" value={current.earned_rounding ?? "none"}
                      onChange={e => set("earned_rounding", e.target.value as EarnedRounding)}>
                      {(Object.keys(EARNED_ROUNDING_LABELS) as EarnedRounding[]).map(k => (
                        <option key={k} value={k}>{EARNED_ROUNDING_LABELS[k]}{k === "none" ? " (default)" : ""}</option>
                      ))}
                    </select>
                  </div>
                )}
                <div className="text-[11px]" style={{ color: "var(--on-variant)" }}>
                  <strong>Gross-based LOP</strong>: components are paid at their monthly amount and LOP / days outside
                  employment are one deduction (current method). <strong>Component-wise earned salary</strong>: each
                  component is paid as monthly amount × pay days ÷ month days (Salary Days Basis above), and Gross is the
                  sum of the earned components — LOP is shown for reference, not deducted again. Components marked
                  &ldquo;not prorated&rdquo; are paid in full. Monthly CTC and components are unchanged. PF / ESI / PT stay
                  on their current basis. Applies to payroll computed or recomputed after saving.
                </div>
              </div>

              {/* Performance Allowance withholding (off by default) */}
              <div className="flex flex-col gap-2 pt-3 border-t border-[var(--outline-v)]">
                <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>Performance Allowance</div>
                <label className="flex items-center gap-2 text-[13px]" style={{ color: "var(--on-bg)" }}>
                  <input type="checkbox" checked={current.withhold_performance_allowance ?? false}
                    onChange={e => set("withhold_performance_allowance", e.target.checked)} />
                  Withhold earned Performance Allowance from Final Payable
                </label>
                <div className="text-[11px]" style={{ color: "var(--on-variant)" }}>
                  Components whose payslip line is <strong>Performance Allowance</strong> stay in gross and Net Pay
                  (statutory amounts unchanged); their earned amount is held back from Final Payable — the amount
                  transferred — and kept as the employee&apos;s balance. Release it with a Payroll Adjustment of type
                  &ldquo;Performance Allowance release&rdquo;. Off by default.
                </div>
              </div>

              {/* Payslip presentation for this branch (amounts unaffected) */}
              <div className="flex flex-col gap-3 pt-3 border-t border-[var(--outline-v)]">
                <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>Payslip</div>
                <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
                  <div>
                    <label className="field-label">Layout</label>
                    <select className="field-input" value={current.payslip_template ?? ""}
                      onChange={e => set("payslip_template", e.target.value as BranchPayrollConfig["payslip_template"])}>
                      <option value="">Company setting</option>
                      <option value="standard">Standard</option>
                      <option value="wage_slip">Wage slip</option>
                      <option value="tabular">Tabular</option>
                    </select>
                  </div>
                  <div>
                    <label className="field-label">Client / principal employer</label>
                    <input className="field-input" maxLength={200} placeholder="Optional — printed on wage slips"
                      value={current.principal_employer_name ?? ""}
                      onChange={e => set("principal_employer_name", e.target.value)} />
                  </div>
                  {(payrollSettings?.payslip_component_catalog?.length ?? 0) > 0 && (
                    <div>
                      <label className="field-label">Payslip components</label>
                      <select className="field-input" value={branchHidden === null ? "" : "custom"} disabled={!canEditComponents}
                        onChange={e => set("payslip_hidden", e.target.value ? [...companyHidden] : null)}>
                        <option value="">Company setting</option>
                        <option value="custom">Custom for this branch</option>
                      </select>
                    </div>
                  )}
                </div>
                {(payrollSettings?.payslip_component_catalog?.length ?? 0) > 0 && (
                  <>
                    {!canEditComponents && (
                      <div className="text-[11px]" style={{ color: "var(--outline)" }}>
                        You can change payslip components only for your own branch.
                      </div>
                    )}
                    <PayslipComponentsPicker catalog={payrollSettings?.payslip_component_catalog ?? []}
                      hidden={branchHidden ?? companyHidden}
                      onChange={next => set("payslip_hidden", next)}
                      disabled={branchHidden === null || !canEditComponents} />
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function NumField({ label, placeholder, value, onChange }: {
  label: string;
  placeholder: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div>
      <label className="block text-[12px] font-semibold text-gray-700 mb-1">{label}</label>
      <input
        type="number"
        step="0.01"
        min={0}
        placeholder={placeholder}
        value={value}
        onChange={e => onChange(e.target.value)}
        className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-300"
      />
    </div>
  );
}
