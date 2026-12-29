"use client";

import { useEffect, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import ToggleSwitch from "@/components/ToggleSwitch";
import MasterDataHint, { type MasterSource } from "@/components/masterData/MasterDataHint";
import type { CarryForwardType, CarryForwardMode, LeavePolicyCarryForwardSettings } from "@/types/leave";
import EligibilitySection from "./EligibilitySection";
import CarryForwardSettingsSection from "./CarryForwardSettingsSection";

// Full shape of GET /leave/policy/ list items — includes both the existing
// Leave Types fields (annual_days, can_carry_forward, ...) and the policy
// rule fields this tab edits. This tab never reads/writes the Leave Types
// fields — those stay exclusively owned by PolicyTab.tsx. The 3 carry-forward
// settings fields (carry_forward_type/mode/expiry_days) are the exception:
// they're edited here, in their own "Carry Forward Settings" section, saved
// via a separate partial PATCH rather than the rules PUT below.
export interface LeavePolicy {
  id:                  number;
  leave_type:          string;
  leave_type_display:  string;
  annual_days:         string;
  can_carry_forward:   boolean;
  max_carry_forward_days: number;
  carry_forward_type:        CarryForwardType;
  carry_forward_mode:        CarryForwardMode;
  carry_forward_expiry_days: number;
  policy_note:         string;
  is_active:           boolean;

  minimum_leave_duration:   string;
  maximum_leave_duration:   number;
  maximum_consecutive_days: number;
  minimum_notice_period:    number;
  allow_half_day:           boolean;
  allow_backdated_leave:    boolean;
  maximum_backdated_days:   number;
  allow_future_leave:       boolean;
  maximum_future_days:      number;

  sandwich_leave_enabled:  boolean;
  count_holidays_as_leave: boolean;
  count_weekoffs_as_leave: boolean;

  applicable_branches:         string[];
  applicable_departments:      string[];
  applicable_designations:     string[];
  applicable_employment_types: string[];
  applicable_gender:           string;
  minimum_service_period:      number;
  /** "annual": credited to every eligible employee each year. "on_request": granted per case when an eligible employee applies (maternity, paternity). */
  grant_mode:                  "annual" | "on_request";

  attachment_required:            boolean;
  medical_certificate_required:   boolean;
  medical_certificate_after_days: number;

  allow_negative_balance:    boolean;
  convert_to_lop:            boolean;
  allow_leave_cancellation:  boolean;
  cancellation_allowed_until: number;

  allow_probation_leave:     boolean;
  allow_notice_period_leave: boolean;
  allow_leave_extension:     boolean;
  allow_leave_combination:   boolean;

  updated_at: string;
}

// Exactly the fields this tab edits and PUTs back — never annual_days,
// carry-forward, policy_note, or is_active (Leave Types tab owns those).
export interface PolicyRuleFields {
  minimum_leave_duration:   number;
  maximum_leave_duration:   number;
  maximum_consecutive_days: number;
  minimum_notice_period:    number;
  allow_half_day:           boolean;
  allow_backdated_leave:    boolean;
  maximum_backdated_days:   number;
  allow_future_leave:       boolean;
  maximum_future_days:      number;

  sandwich_leave_enabled:  boolean;
  count_holidays_as_leave: boolean;
  count_weekoffs_as_leave: boolean;

  applicable_branches:         string[];
  applicable_departments:      string[];
  applicable_designations:     string[];
  applicable_employment_types: string[];
  applicable_gender:           string;
  minimum_service_period:      number;
  /** "annual": credited to every eligible employee each year. "on_request": granted per case when an eligible employee applies (maternity, paternity). */
  grant_mode:                  "annual" | "on_request";

  attachment_required:            boolean;
  medical_certificate_required:   boolean;
  medical_certificate_after_days: number;

  allow_negative_balance:     boolean;
  convert_to_lop:             boolean;
  allow_leave_cancellation:   boolean;
  cancellation_allowed_until: number;

  allow_probation_leave:     boolean;
  allow_notice_period_leave: boolean;
  allow_leave_extension:     boolean;
  allow_leave_combination:   boolean;
}

function defaultRules(): PolicyRuleFields {
  return {
    minimum_leave_duration: 0.5, maximum_leave_duration: 0, maximum_consecutive_days: 0, minimum_notice_period: 0,
    allow_half_day: true, allow_backdated_leave: false, maximum_backdated_days: 0,
    allow_future_leave: true, maximum_future_days: 0,
    sandwich_leave_enabled: false, count_holidays_as_leave: false, count_weekoffs_as_leave: false,
    applicable_branches: [], applicable_departments: [], applicable_designations: [],
    applicable_employment_types: [], applicable_gender: "all", minimum_service_period: 0, grant_mode: "annual",
    attachment_required: false, medical_certificate_required: false, medical_certificate_after_days: 3,
    allow_negative_balance: false, convert_to_lop: false,
    allow_leave_cancellation: true, cancellation_allowed_until: 0,
    allow_probation_leave: false, allow_notice_period_leave: false,
    allow_leave_extension: false, allow_leave_combination: false,
  };
}

function extractRules(p: LeavePolicy): PolicyRuleFields {
  return {
    minimum_leave_duration:   Number(p.minimum_leave_duration),
    maximum_leave_duration:   Number(p.maximum_leave_duration),
    maximum_consecutive_days: Number(p.maximum_consecutive_days),
    minimum_notice_period:    Number(p.minimum_notice_period),
    allow_half_day:           p.allow_half_day,
    allow_backdated_leave:    p.allow_backdated_leave,
    maximum_backdated_days:   Number(p.maximum_backdated_days),
    allow_future_leave:       p.allow_future_leave,
    maximum_future_days:      Number(p.maximum_future_days),
    sandwich_leave_enabled:   p.sandwich_leave_enabled,
    count_holidays_as_leave:  p.count_holidays_as_leave,
    count_weekoffs_as_leave:  p.count_weekoffs_as_leave,
    applicable_branches:         p.applicable_branches ?? [],
    applicable_departments:      p.applicable_departments ?? [],
    applicable_designations:     p.applicable_designations ?? [],
    applicable_employment_types: p.applicable_employment_types ?? [],
    applicable_gender:            p.applicable_gender || "all",
    minimum_service_period:      Number(p.minimum_service_period),
    grant_mode:                  p.grant_mode === "on_request" ? "on_request" : "annual",
    attachment_required:            p.attachment_required,
    medical_certificate_required:   p.medical_certificate_required,
    medical_certificate_after_days: Number(p.medical_certificate_after_days),
    allow_negative_balance:     p.allow_negative_balance,
    convert_to_lop:             p.convert_to_lop,
    allow_leave_cancellation:   p.allow_leave_cancellation,
    cancellation_allowed_until: Number(p.cancellation_allowed_until),
    allow_probation_leave:     p.allow_probation_leave,
    allow_notice_period_leave: p.allow_notice_period_leave,
    allow_leave_extension:     p.allow_leave_extension,
    allow_leave_combination:   p.allow_leave_combination,
  };
}

function defaultCf(): LeavePolicyCarryForwardSettings {
  return { can_carry_forward: false, carry_forward_type: "limited", max_carry_forward_days: 0, carry_forward_mode: "automatic", carry_forward_expiry_days: 0 };
}

function extractCf(p: LeavePolicy): LeavePolicyCarryForwardSettings {
  return {
    can_carry_forward:         p.can_carry_forward,
    carry_forward_type:        p.carry_forward_type ?? "limited",
    max_carry_forward_days:    Number(p.max_carry_forward_days) || 0,
    carry_forward_mode:        p.carry_forward_mode ?? "automatic",
    carry_forward_expiry_days: Number(p.carry_forward_expiry_days) || 0,
  };
}

// ── Small field-row helpers — shared with EligibilitySection ───────────────────

export function ToggleRow({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, padding: "10px 0" }}>
      <span style={{ fontSize: 13, fontWeight: 500, color: "var(--on-bg)" }}>{label}</span>
      <ToggleSwitch checked={checked} onChange={onChange} />
    </div>
  );
}

export function NumberRow({ label, value, onChange, suffix, step = 1 }: { label: string; value: number; onChange: (v: number) => void; suffix?: string; step?: number }) {
  return (
    <div className="field-group mb-16">
      <label className="field-label">{label}{suffix ? ` (${suffix})` : ""}</label>
      <input className="field-input" type="number" min={0} step={step} value={value} onChange={e => onChange(Number(e.target.value))} />
    </div>
  );
}

interface MultiCheckRowProps {
  label: string; options: string[]; selected: string[]; onChange: (v: string[]) => void;
  /** Set when the options are master records: an empty list then offers "(+) Add". */
  master?: MasterSource;
}

export function MultiCheckRow({ label, options, selected, onChange, master }: MultiCheckRowProps) {
  const t = useT();
  function toggle(opt: string) {
    onChange(selected.includes(opt) ? selected.filter(o => o !== opt) : [...selected, opt]);
  }
  const isEmpty = options.length === 0;
  return (
    <div className="field-group mb-16" style={{ gridColumn: "1 / -1" }}>
      <label className="field-label">
        {label} <span style={{ fontWeight: 400, color: "var(--on-variant)" }}>({selected.length === 0 ? t("All") : t("{count} selected", { count: selected.length })})</span>
      </label>
      {!(isEmpty && master && !master.list.loading) && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14, padding: "10px 12px", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", maxHeight: 140, overflowY: "auto" }}>
          {isEmpty ? (
            <span style={{ fontSize: 12, color: "var(--on-variant)" }}>{master ? t("Loading…") : t("No options available.")}</span>
          ) : options.map(opt => (
            <label key={opt} className="module-check">
              <input type="checkbox" checked={selected.includes(opt)} onChange={() => toggle(opt)} />
              <span>{opt}</span>
            </label>
          ))}
        </div>
      )}
      {master && <MasterDataHint {...master} count={options.length} />}
    </div>
  );
}

function Section({ icon, title, children }: { icon: string; title: string; children: React.ReactNode }) {
  return (
    <div className="card mb-20">
      <div className="card-header">
        <div className="card-title"><i className={`ti ${icon}`} /> {title}</div>
      </div>
      <div style={{ padding: "20px 24px" }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 24px" }}>
          {children}
        </div>
      </div>
    </div>
  );
}

export default function LeavePoliciesTab() {
  const t = useT();
  const { showToast } = useToast();
  const policyList = useFetch<LeavePolicy[]>(API.leave.policy);
  const { data: policies, loading: loadingList, refetch } = policyList;
  const [selectedType, setSelectedType] = useState("");
  const [rules,  setRules]  = useState<PolicyRuleFields | null>(null);
  const [saving, setSaving] = useState(false);

  // ── Carry Forward Settings section state ──────────────────────────────────
  const [cf, setCf] = useState<LeavePolicyCarryForwardSettings | null>(null);
  // "Never Expire" vs "Expire After N days" is tracked separately from the
  // numeric field itself — both radios can legitimately correspond to the
  // same value (0) transiently while the user is mid-edit.
  const [cfExpiryMode, setCfExpiryMode] = useState<"never" | "after">("never");
  const [cfErrors,    setCfErrors]    = useState<{ max_carry_forward_days?: string; carry_forward_expiry_days?: string }>({});
  const [cfSaveError, setCfSaveError] = useState<string | null>(null);

  const list = policies ?? [];

  useEffect(() => {
    if (!selectedType && policies && policies.length > 0) {
      setSelectedType(policies[0].leave_type);
    }
  }, [policies, selectedType]);

  useEffect(() => {
    if (!selectedType) { setRules(null); setCf(null); return; }
    const policy = (policies ?? []).find(p => p.leave_type === selectedType);
    setRules(policy ? extractRules(policy) : defaultRules());
    const nextCf = policy ? extractCf(policy) : defaultCf();
    setCf(nextCf);
    setCfExpiryMode(nextCf.carry_forward_expiry_days > 0 ? "after" : "never");
    setCfErrors({});
    setCfSaveError(null);
  }, [selectedType, policies]);

  function setField<K extends keyof PolicyRuleFields>(key: K, value: PolicyRuleFields[K]) {
    setRules(prev => prev ? { ...prev, [key]: value } : prev);
  }

  function setCfField<K extends keyof LeavePolicyCarryForwardSettings>(key: K, value: LeavePolicyCarryForwardSettings[K]) {
    setCfErrors(prev => { const n = { ...prev }; delete n[key as "max_carry_forward_days" | "carry_forward_expiry_days"]; return n; });
    setCf(prev => prev ? { ...prev, [key]: value } : prev);
  }

  function discard() {
    const policy = list.find(p => p.leave_type === selectedType);
    setRules(policy ? extractRules(policy) : defaultRules());
    const nextCf = policy ? extractCf(policy) : defaultCf();
    setCf(nextCf);
    setCfExpiryMode(nextCf.carry_forward_expiry_days > 0 ? "after" : "never");
    setCfErrors({});
    setCfSaveError(null);
  }

  function validateCf(): boolean {
    if (!cf) return true;
    const e: typeof cfErrors = {};
    if (cf.can_carry_forward && cf.carry_forward_type === "limited" && (!cf.max_carry_forward_days || cf.max_carry_forward_days < 1)) {
      e.max_carry_forward_days = t("Required when type is Limited");
    }
    if (cf.can_carry_forward && cfExpiryMode === "after" && (!cf.carry_forward_expiry_days || cf.carry_forward_expiry_days < 1)) {
      e.carry_forward_expiry_days = t("Enter number of days");
    }
    setCfErrors(e);
    return Object.keys(e).length === 0;
  }

  async function save() {
    if (!rules || !selectedType || !cf) return;
    if (!validateCf()) return;
    setSaving(true);
    setCfSaveError(null);
    try {
      const res = await clientApi.put<{ message: string }>(API.leave.policyDetail(selectedType), rules);
      // Carry-forward settings save as their own partial update, in the same
      // submit action — no separate save button, per the given spec.
      try {
        const cfPayload = {
          can_carry_forward:         cf.can_carry_forward,
          carry_forward_type:        cf.carry_forward_type,
          max_carry_forward_days:    cf.max_carry_forward_days,
          carry_forward_mode:        cf.carry_forward_mode,
          carry_forward_expiry_days: cfExpiryMode === "never" ? 0 : cf.carry_forward_expiry_days,
        };
        await clientApi.patch<{ message: string }>(API.leave.policyDetail(selectedType), cfPayload);
        showToast(res.data.message || t("Policy updated."), "success");
        refetch();
      } catch (cfErr: unknown) {
        const status = (cfErr as { status?: number })?.status;
        const msg    = (cfErr as { message?: string })?.message;
        if (status === 403) {
          showToast(t("You don't have permission to edit leave policies."), "error");
        } else {
          setCfSaveError(msg || t("Failed to save carry-forward settings."));
        }
        refetch(); // rules half of the save already succeeded — reflect that
      }
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
      showToast(msg || t("Failed to save leave policy."), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="scope-banner flex items-center gap-4 flex-wrap">
        <i className="ti ti-info-circle text-[22px] text-[var(--primary)] flex-shrink-0" />
        <div className="flex-1 min-w-[240px]">
          <div className="text-[13px] font-semibold text-[var(--on-bg)]">
            {t("Configuring rules for one leave type at a time")}
          </div>
          <div className="text-xs text-[var(--on-variant)] mt-0.5">
            {t("Every section below — Leave Application Rules, Holiday & Week-off Rules, Eligibility Rules, Documentation Rules, Leave Restrictions, and Additional Rules — applies only to the leave type selected here, not to any other leave type.")}
          </div>
        </div>
        <div className="field-group min-w-[260px]">
          <label className="field-label">{t("Leave Type")}</label>
          <select className="field-input field-select" value={selectedType} onChange={e => setSelectedType(e.target.value)}>
            {list.map(item => (
              <option key={item.leave_type} value={item.leave_type}>{item.leave_type_display}</option>
            ))}
          </select>
          {/* Only while there is no leave type at all: loading the list again would undo unsaved changes to the rules below. */}
          {list.length === 0 && <MasterDataHint kind="leaveType" count={0} list={policyList} />}
        </div>
      </div>

      {!loadingList && list.length === 0 ? null : loadingList || !rules ? (
        <div style={{ padding: "60px 24px", textAlign: "center", color: "var(--on-variant)" }}>
          <i className="ti ti-loader-2" style={{ fontSize: 22, animation: "spin 1s linear infinite" }} /> &nbsp;{t("Loading policy…")}
        </div>
      ) : (
        <>
          <Section icon="ti-calendar-time" title={t("Leave Application Rules")}>
            <NumberRow label={t("Minimum Leave Duration")} suffix={t("days")} step={0.5} value={rules.minimum_leave_duration} onChange={v => setField("minimum_leave_duration", v)} />
            <NumberRow label={t("Maximum Leave Duration")} suffix={t("0 = unlimited")} value={rules.maximum_leave_duration} onChange={v => setField("maximum_leave_duration", v)} />
            <NumberRow label={t("Maximum Consecutive Days")} suffix={t("0 = unlimited")} value={rules.maximum_consecutive_days} onChange={v => setField("maximum_consecutive_days", v)} />
            <NumberRow label={t("Minimum Notice Period")} suffix={t("days")} value={rules.minimum_notice_period} onChange={v => setField("minimum_notice_period", v)} />
            <div style={{ gridColumn: "1 / -1" }}><ToggleRow label={t("Allow Half-Day Leave")} checked={rules.allow_half_day} onChange={v => setField("allow_half_day", v)} /></div>
            <div style={{ gridColumn: "1 / -1" }}><ToggleRow label={t("Allow Backdated Leave")} checked={rules.allow_backdated_leave} onChange={v => setField("allow_backdated_leave", v)} /></div>
            {rules.allow_backdated_leave && (
              <NumberRow label={t("Maximum Backdated Days")} suffix={t("days")} value={rules.maximum_backdated_days} onChange={v => setField("maximum_backdated_days", v)} />
            )}
            <div style={{ gridColumn: "1 / -1" }}><ToggleRow label={t("Allow Future Leave")} checked={rules.allow_future_leave} onChange={v => setField("allow_future_leave", v)} /></div>
            {rules.allow_future_leave && (
              <NumberRow label={t("Maximum Future Days")} suffix={t("0 = unlimited")} value={rules.maximum_future_days} onChange={v => setField("maximum_future_days", v)} />
            )}
          </Section>

          <Section icon="ti-calendar-star" title={t("Holiday & Week-off Rules")}>
            <ToggleRow label={t("Sandwich Leave Enabled")} checked={rules.sandwich_leave_enabled} onChange={v => setField("sandwich_leave_enabled", v)} />
            <ToggleRow label={t("Count Holidays as Leave")} checked={rules.count_holidays_as_leave} onChange={v => setField("count_holidays_as_leave", v)} />
            <ToggleRow label={t("Count Week-offs as Leave")} checked={rules.count_weekoffs_as_leave} onChange={v => setField("count_weekoffs_as_leave", v)} />
          </Section>

          <EligibilitySection rules={rules} setField={setField} />

          <Section icon="ti-file-certificate" title={t("Documentation Rules")}>
            <ToggleRow label={t("Attachment Required")} checked={rules.attachment_required} onChange={v => setField("attachment_required", v)} />
            <ToggleRow label={t("Medical Certificate Required")} checked={rules.medical_certificate_required} onChange={v => setField("medical_certificate_required", v)} />
            {rules.medical_certificate_required && (
              <NumberRow label={t("Certificate Required After")} suffix={t("days")} value={rules.medical_certificate_after_days} onChange={v => setField("medical_certificate_after_days", v)} />
            )}
          </Section>

          <Section icon="ti-forbid-2" title={t("Leave Restrictions")}>
            <ToggleRow label={t("Allow Negative Balance")} checked={rules.allow_negative_balance} onChange={v => setField("allow_negative_balance", v)} />
            <ToggleRow label={t("Convert Insufficient Balance to LOP")} checked={rules.convert_to_lop} onChange={v => setField("convert_to_lop", v)} />
            <div style={{ gridColumn: "1 / -1" }}><ToggleRow label={t("Allow Leave Cancellation")} checked={rules.allow_leave_cancellation} onChange={v => setField("allow_leave_cancellation", v)} /></div>
            {rules.allow_leave_cancellation && (
              <NumberRow label={t("Cancellation Allowed Until")} suffix={t("days before start")} value={rules.cancellation_allowed_until} onChange={v => setField("cancellation_allowed_until", v)} />
            )}
          </Section>

          <Section icon="ti-adjustments" title={t("Additional Rules")}>
            <ToggleRow label={t("Allow Leave During Probation")} checked={rules.allow_probation_leave} onChange={v => setField("allow_probation_leave", v)} />
            <ToggleRow label={t("Allow Leave During Notice Period")} checked={rules.allow_notice_period_leave} onChange={v => setField("allow_notice_period_leave", v)} />
            <ToggleRow label={t("Allow Leave Extension")} checked={rules.allow_leave_extension} onChange={v => setField("allow_leave_extension", v)} />
            <ToggleRow label={t("Allow Combining Leave Types")} checked={rules.allow_leave_combination} onChange={v => setField("allow_leave_combination", v)} />
          </Section>

          {cf && (
            <CarryForwardSettingsSection
              cf={cf}
              expiryMode={cfExpiryMode}
              onExpiryModeChange={setCfExpiryMode}
              setField={setCfField}
              errors={cfErrors}
              saveError={cfSaveError}
            />
          )}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 12, marginTop: 4 }}>
            <button className="btn btn-ghost" onClick={discard} disabled={saving}>{t("Discard Changes")}</button>
            <button className="btn btn-filled" onClick={save} disabled={saving}>
              {saving ? <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> {t("Saving…")}</> : t("Save Policy")}
            </button>
          </div>
        </>
      )}
    </>
  );
}
