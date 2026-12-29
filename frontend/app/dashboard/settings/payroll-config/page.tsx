"use client";

import { useState } from "react";
import { useUrlTab } from "@/hooks/useUrlTab";
import { useT } from "@/hooks/useI18n";
import { useRouter } from "next/navigation";
import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { PayrollSettings } from "@/types/payroll";
import { DEFAULT_VISIBLE_PAY_LINE_CODES, PAY_BREAKUP_LINE_GROUPS } from "@/lib/payBreakup";
import SalaryStructuresTab from "./_components/SalaryStructuresTab";
import StatutoryConfigTab from "./_components/StatutoryConfigTab";
import BranchConfigTab from "./_components/BranchConfigTab";
import AllowanceCatalogueTab from "./_components/AllowanceCatalogueTab";
import CommitteeApprovalSettings from "./_components/CommitteeApprovalSettings";
import EpsCeilingFields from "./_components/EpsCeilingFields";

type TabId = "run" | "structures" | "allowances" | "statutory" | "branch";

const CONFIG_TAB_IDS: readonly TabId[] = ["run", "structures", "allowances", "statutory", "branch"];

const TABS: { id: TabId; icon: string; label: string }[] = [
  { id: "run",       icon: "ti-settings",     label: "Payroll Run Settings"  },
  { id: "structures",icon: "ti-stack",         label: "Salary Structures"     },
  { id: "allowances",icon: "ti-coin",          label: "Allowances"             },
  { id: "statutory", icon: "ti-building-bank", label: "Statutory Config"      },
  { id: "branch",    icon: "ti-building",      label: "Company Code Config"   },
];

// Rates the server needs as numbers: an emptied box would otherwise be sent as "" and refused with a field code.
const REQUIRED_RATE_FIELDS: { key: "eps_rate" | "edli_rate" | "epf_admin_rate"; label: string }[] = [
  { key: "eps_rate", label: "EPS Rate (%)" },
  { key: "edli_rate", label: "EDLI Rate (%)" },
  { key: "epf_admin_rate", label: "EPF Admin Rate (%)" },
];

export default function PayrollConfigPage() {
  const t = useT();
  const router  = useRouter();
  const [tab,   setTab]   = useUrlTab<TabId>(CONFIG_TAB_IDS, "run");
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<{ text: string; isError: boolean } | null>(null);
  const canEditPayroll = usePermission("payroll.edit");
  // The committee check is a settings admin's call (the server refuses anyone else), and saving needs payroll.edit too.
  const canEditCommittee = usePermission("settings.edit") && canEditPayroll;

  const { data: settings, loading, refetch } = useFetch<PayrollSettings>(API.payroll.settings);

  const [form, setForm] = useState<Partial<PayrollSettings>>({});
  const draft: Partial<PayrollSettings> = { ...settings, ...form };

  function set<K extends keyof PayrollSettings>(key: K, value: PayrollSettings[K]) {
    setForm(prev => ({ ...prev, [key]: value }));
  }

  function togglePayLineVisibility(code: string, isVisible: boolean) {
    const visibleLines = draft.basic_pay_visible_lines ?? [...DEFAULT_VISIBLE_PAY_LINE_CODES];
    set(
      "basic_pay_visible_lines",
      isVisible ? visibleLines.filter(lineCode => lineCode !== code) : [...visibleLines, code],
    );
  }

  async function saveSettings() {
    const emptyRate = REQUIRED_RATE_FIELDS.find(({ key }) => key in form && (String(form[key] ?? "").trim() === "" || Number.isNaN(Number(form[key]))));
    if (emptyRate) {
      setSaveMsg({ text: t("{label} is required.", { label: t(emptyRate.label) }), isError: true });
      return;
    }
    setSaving(true);
    setSaveMsg(null);
    try {
      await clientApi.put(API.payroll.settings, form);
      setSaveMsg({ text: t("Settings saved."), isError: false });
      setForm({});
      refetch();
    } catch (err: unknown) {
      const msg = (err as { message?: string })?.message || t("Failed to save. Please try again.");
      setSaveMsg({ text: msg, isError: true });
    } finally {
      setSaving(false);
      setTimeout(() => setSaveMsg(null), 5000);
    }
  }

  const hasChanges = Object.keys(form).length > 0;

  return (
    <>
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <button
            onClick={() => router.push("/dashboard/settings")}
            className="flex items-center gap-1.5 text-[13px] text-[var(--on-variant)] hover:text-[var(--on-bg)] mb-2 transition-colors"
          >
            <i className="ti ti-arrow-left text-sm" /> {t("Settings")}
          </button>
          <h1 className="text-[22px] font-bold leading-tight" style={{ color: "var(--on-bg)" }}>{t("Payroll Configuration")}</h1>
          <p className="text-[13px] mt-0.5" style={{ color: "var(--on-variant)" }}>
            {t("Salary structures, statutory rules, and payroll cycle settings")}
          </p>
        </div>
        {tab === "run" && hasChanges && (
          <button
            onClick={saveSettings}
            disabled={saving}
            className="btn btn-filled disabled:opacity-50"
          >
            {saving
              ? <><i className="ti ti-loader-2 animate-spin text-sm" /> {t("Saving…")}</>
              : <><i className="ti ti-device-floppy text-sm" /> {t("Save Settings")}</>}
          </button>
        )}
      </div>

      {saveMsg && (
        <div className={`alert mb-4 ${saveMsg.isError ? "alert-error" : "alert-success"}`}>
          {saveMsg.text}
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 mb-5 p-1 rounded-xl w-fit max-w-full overflow-x-auto" style={{ background: "var(--bg-mid)" }}>
        {TABS.map(tabItem => (
          <button
            key={tabItem.id}
            onClick={() => setTab(tabItem.id)}
            className={`flex shrink-0 items-center gap-2 whitespace-nowrap px-4 py-2 rounded-lg text-[13px] font-medium transition-all ${
              tab === tabItem.id
                ? "bg-[var(--surface)] text-[var(--primary)] shadow font-semibold"
                : "text-[var(--on-variant)] hover:text-[var(--on-bg)]"
            }`}
          >
            <i className={`ti ${tabItem.icon} text-sm`} /> {t(tabItem.label)}
          </button>
        ))}
      </div>

      {/* ── Payroll Run Settings ── */}
      {tab === "run" && (
        <div className="card">
          <div className="px-5 py-4 border-b border-[var(--outline-v)]">
            <div className="font-semibold" style={{ color: "var(--on-bg)" }}>{t("Payroll Cycle & Approval Settings")}</div>
            <div className="text-[12px] mt-0.5" style={{ color: "var(--outline)" }}>{t("Controls how payroll cycles are defined, approved and paid")}</div>
          </div>

          {loading ? (
            <div className="px-5 py-10 text-center text-sm" style={{ color: "var(--outline)" }}>
              <i className="ti ti-loader-2 animate-spin text-lg" />
              <div className="mt-2">{t("Loading settings…")}</div>
            </div>
          ) : (
            <>
              {/* Cycle dates */}
              <div className="px-5 py-5 border-b border-[var(--outline-v)]">
                <div className="text-[12px] font-bold uppercase tracking-wider mb-3" style={{ color: "var(--on-variant)" }}>{t("Salary Cycle")}</div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("Cycle Start Day")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Day of month the cycle begins")}</div>
                    <input
                      type="number"
                      min={1} max={31}
                      value={draft.cycle_start_day ?? ""}
                      onChange={e => set("cycle_start_day", Number(e.target.value))}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("Cycle End Day")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Day of month the cycle ends")}</div>
                    <input
                      type="number"
                      min={1} max={31}
                      value={draft.cycle_end_day ?? ""}
                      onChange={e => set("cycle_end_day", Number(e.target.value))}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("Pay Day")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Day salary is credited to employees")}</div>
                    <input
                      type="number"
                      min={1} max={31}
                      value={draft.pay_day ?? ""}
                      onChange={e => set("pay_day", Number(e.target.value))}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                </div>
              </div>

              {/* Approval */}
              <div className="px-5 py-5 border-b border-[var(--outline-v)]">
                <div className="text-[12px] font-bold uppercase tracking-wider mb-3" style={{ color: "var(--on-variant)" }}>{t("Approval Workflow")}</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("Attendance Approval Levels")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Who must approve attendance before payroll can run")}</div>
                    <div className="flex gap-2">
                      {(["L1", "L1_L2"] as const).map(level => (
                        <button
                          key={level}
                          onClick={() => set("approval_levels", level)}
                          className={`flex-1 py-2 rounded-lg text-[12px] font-semibold border transition-all ${
                            draft.approval_levels === level
                              ? "bg-[var(--primary)] text-white border-[var(--primary)]"
                              : "border-[var(--outline-v)] text-[var(--on-variant)] hover:border-[var(--primary-c)]"
                          }`}
                        >
                          {level === "L1" ? t("Manager only (L1)") : t("Manager + HR (L1 + L2)")}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("Employee Query Window (hours)")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("How long employees have to raise payslip queries")}</div>
                    <input
                      type="number"
                      min={1} max={168}
                      value={draft.employee_query_window_hours ?? ""}
                      onChange={e => set("employee_query_window_hours", Number(e.target.value))}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("Default Working Days per Month")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Used for a payslip when there is no attendance for the cycle yet")}</div>
                    <input
                      type="number"
                      min={1} max={31}
                      value={draft.default_working_days_per_month ?? ""}
                      onChange={e => set("default_working_days_per_month", Number(e.target.value))}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                </div>
              </div>

              <CommitteeApprovalSettings
                isEnabled={draft.committee_approval_enabled ?? false}
                requiredApprovals={draft.committee_l1_required_approvals ?? 1}
                isSeparateRelease={draft.separate_payroll_release_required ?? false}
                canEdit={canEditCommittee}
                onEnabledChange={isEnabled => set("committee_approval_enabled", isEnabled)}
                onRequiredApprovalsChange={count => set("committee_l1_required_approvals", count)}
                onSeparateReleaseChange={isRequired => set("separate_payroll_release_required", isRequired)}
              />

              {/* EPF / Statutory Rates */}
              <div className="px-5 py-5 border-b border-[var(--outline-v)]">
                <div className="text-[12px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--on-variant)" }}>{t("EPF / EDLI Statutory Rates")}</div>
                <div className="text-[11px] mb-3" style={{ color: "var(--outline)" }}>
                  {t("EPFO-mandated rates. Update here when the law changes — no code change required.")}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("EPS Rate (%)")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Employer Pension Scheme contribution")}</div>
                    <input
                      type="number" step="0.01" min={0} max={100}
                      value={draft.eps_rate ?? ""}
                      onChange={e => set("eps_rate", e.target.value)}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("EDLI Rate (%)")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Employees Deposit Linked Insurance")}</div>
                    <input
                      type="number" step="0.01" min={0} max={100}
                      value={draft.edli_rate ?? ""}
                      onChange={e => set("edli_rate", e.target.value)}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("EDLI Wage Ceiling (₹)")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Dated statutory ceiling: ₹15,000, then ₹25,000 from 17 Sep 2026")}</div>
                    <div className="field-static">{t("Follows the PF wage ceiling in force")}</div>
                  </div>
                  <div>
                    <label className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>{t("EPF Admin Rate (%)")}</label>
                    <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Administrative / inspection charges")}</div>
                    <input
                      type="number" step="0.01" min={0} max={100}
                      value={draft.epf_admin_rate ?? ""}
                      onChange={e => set("epf_admin_rate", e.target.value)}
                      className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)]"
                    />
                  </div>
                </div>
                {/* A new ceiling needs its own start date, so changing the amount clears the date for the admin to choose. */}
                <EpsCeilingFields
                  ceiling={draft.eps_wage_ceiling ?? ""}
                  effectiveFrom={draft.eps_wage_ceiling_from ?? ""}
                  canEdit={canEditCommittee}
                  onCeilingChange={value => setForm(prev => ({ ...prev, eps_wage_ceiling: value, eps_wage_ceiling_from: prev.eps_wage_ceiling_from ?? "" }))}
                  onEffectiveFromChange={isoDate => set("eps_wage_ceiling_from", isoDate)}
                />
              </div>

              {/* Basic Pay editor visibility */}
              <div className="px-5 py-5 border-b border-[var(--outline-v)]">
                <div className="text-[12px] font-bold uppercase tracking-wider mb-1" style={{ color: "var(--on-variant)" }}>
                  {t("Basic Pay Editor Fields")}
                </div>
                <p className="text-[11px] mb-4" style={{ color: "var(--outline)" }}>
                  {t("Choose which rows appear in the employee Basic Pay editor. Hiding a row changes visibility only; it remains included in calculations and existing pay records.")}
                </p>
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                  {PAY_BREAKUP_LINE_GROUPS.map(group => (
                    <fieldset key={group.label} className="rounded-xl border border-[var(--outline-v)] p-4">
                      <legend className="px-1 text-[11px] font-semibold" style={{ color: "var(--on-bg)" }}>{t(group.label)}</legend>
                      <div className="flex flex-col gap-3">
                        {group.lines.map(line => {
                          const visibleLines = draft.basic_pay_visible_lines ?? DEFAULT_VISIBLE_PAY_LINE_CODES;
                          return (
                            <label key={line.code} className="flex items-center gap-2 text-[12px] cursor-pointer" style={{ color: "var(--on-bg)" }}>
                              <input
                                type="checkbox"
                                checked={visibleLines.includes(line.code)}
                                disabled={!canEditPayroll}
                                onChange={event => togglePayLineVisibility(line.code, event.target.checked)}
                              />
                              <span>{t(line.name)}</span>
                            </label>
                          );
                        })}
                      </div>
                    </fieldset>
                  ))}
                </div>
                {!canEditPayroll && (
                  <p className="text-[11px] mt-3" style={{ color: "var(--outline)" }}>
                    {t("You need payroll edit permission to change which fields are visible.")}
                  </p>
                )}
              </div>

              {/* Optional components */}
              <div className="px-5 py-5">
                <div className="text-[12px] font-bold uppercase tracking-wider mb-3" style={{ color: "var(--on-variant)" }}>{t("Optional Payroll Components")}</div>
                <div className="flex flex-col gap-3">
                  <Toggle
                    label={t("Reimbursements")}
                    description={t("Show reimbursements step in payroll wizard and include in payslips")}
                    value={draft.enable_reimbursements ?? false}
                    onChange={v => set("enable_reimbursements", v)}
                  />
                  <Toggle
                    label={t("Bonuses")}
                    description={t("Show bonus step in payroll wizard and include in payslips")}
                    value={draft.enable_bonuses ?? false}
                    onChange={v => set("enable_bonuses", v)}
                  />
                </div>
              </div>

              {hasChanges && (
                <div className="px-5 py-4 border-t border-[var(--outline-v)] flex items-center justify-between" style={{ background: "var(--bg-low)" }}>
                  <span className="text-[12px]" style={{ color: "var(--on-variant)" }}>{t("You have unsaved changes")}</span>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setForm({})}
                      className="btn btn-ghost btn-sm"
                    >
                      {t("Discard")}
                    </button>
                    <button
                      onClick={saveSettings}
                      disabled={saving}
                      className="btn btn-filled disabled:opacity-50"
                    >
                      {saving ? t("Saving…") : t("Save Settings")}
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {tab === "structures" && <SalaryStructuresTab />}
      {tab === "allowances" && <AllowanceCatalogueTab />}
      {tab === "statutory" && <StatutoryConfigTab />}
      {tab === "branch"     && <BranchConfigTab />}
    </>
  );
}

// ── Reusable toggle row ────────────────────────────────────────────────────────

function Toggle({
  label,
  description,
  value,
  onChange,
}: {
  label: string;
  description: string;
  value: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between py-3 px-4 rounded-xl" style={{ background: "var(--bg-low)" }}>
      <div>
        <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>{label}</div>
        <div className="text-[11px] mt-0.5" style={{ color: "var(--outline)" }}>{description}</div>
      </div>
      {/* bg-[color:...]: Tailwind 2.2 emits no CSS for bg-[var(--x)], which left the switch track invisible. */}
      <button
        type="button" role="switch" aria-checked={value} aria-label={label}
        onClick={() => onChange(!value)}
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${value ? "bg-[color:var(--primary)]" : "bg-[color:var(--bg-high)] border border-[color:var(--outline)]"}`}
      >
        <span className={`inline-block h-4 w-4 rounded-full shadow transition-transform ${value ? "translate-x-6" : "translate-x-1"}`} style={{ background: "var(--surface)" }} />
      </button>
    </div>
  );
}
