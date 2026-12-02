"use client";

// Rules the new salary-slip engine uses: what payment days are based on, whether holidays count as working days, how a
// half day and an unmarked day are paid, net pay rounding, and emailing slips. The current payroll engine ignores these.

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";

interface EngineSettings {
  payroll_based_on: "leave" | "attendance";
  include_holidays_in_total_working_days: boolean;
  accounting_enabled: boolean;
  payroll_payable_account: string;
  bank_account_code: string;
  rounding_account_code: string;
  journal_group_by: "none" | "department" | "branch";
  payment_days_divisor: "fixed_26" | "fixed_30" | "calendar_days" | "calendar_minus_holidays";
  daily_wages_fraction_for_half_day: string;
  unmarked_day_rule: "present" | "absent";
  net_pay_rounding: "none" | "nearest" | "up" | "down";
  email_salary_slip_to_employee: boolean;
  password_protect_slip_pdf: boolean;
  slip_password_pattern: string;
  formula_rounding: "half_up" | "half_even";
}

interface SettingsTabProps { canEdit: boolean }

export default function SettingsTab({ canEdit }: SettingsTabProps) {
  const t = useT();
  const { data, refetch } = useFetch<EngineSettings>(API.payroll.settings);
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState<EngineSettings | null>(null);
  const [notice, setNotice] = useState("");
  useEffect(() => { if (data) setForm(data); }, [data]);
  if (!form) return <p className="hint">{t("Loading…")}</p>;
  const set = (patch: Partial<EngineSettings>) => setForm({ ...form, ...patch });

  async function save() {
    if (!form) return;
    const result = await send<EngineSettings>("put", API.payroll.settings, form);
    setNotice(result.ok ? t("Settings saved.") : result.message);
    if (result.ok) refetch();
  }

  return (
    <div style={{ display: "grid", gap: 16, maxWidth: 760 }}>
      <div className="note info"><b>{t("Used by the new payroll engine")}</b>{t("These rules apply to salary slips made by the new engine. Payroll runs today are not affected until you switch over.")}</div>
      <div className="g2">
        <div className="f">
          <label htmlFor="setting-based-on">{t("Payment days are based on")}</label>
          <select id="setting-based-on" className="finput" value={form.payroll_based_on} disabled={!canEdit} onChange={event => set({ payroll_based_on: event.target.value as EngineSettings["payroll_based_on"] })}>
            <option value="attendance">{t("Attendance (absent days are unpaid)")}</option>
            <option value="leave">{t("Leave (approved leave without pay is unpaid)")}</option>
          </select>
        </div>
        <div className="f">
          <label htmlFor="setting-half-day">{t("Paid share of a half day")}</label>
          <input id="setting-half-day" className="finput" inputMode="decimal" value={form.daily_wages_fraction_for_half_day} disabled={!canEdit}
            onChange={event => set({ daily_wages_fraction_for_half_day: event.target.value })} />
          <span className="hint">{t("0.5 = half a day's pay.")}</span>
        </div>
        <div className="f">
          <label htmlFor="setting-divisor">{t("Payment days divisor")}</label>
          <select id="setting-divisor" className="finput" value={form.payment_days_divisor} disabled={!canEdit} onChange={event => set({ payment_days_divisor: event.target.value as EngineSettings["payment_days_divisor"] })}>
            <option value="fixed_26">{t("Fixed 26 days")}</option>
            <option value="fixed_30">{t("Fixed 30 days")}</option>
            <option value="calendar_days">{t("Calendar days of the month")}</option>
            <option value="calendar_minus_holidays">{t("Calendar days minus holidays")}</option>
          </select>
          <span className="hint">{t("Each day of unpaid leave takes one of these days off. Payment days never go below 0.")}</span>
        </div>
        <div className="f">
          <label htmlFor="setting-unmarked">{t("A day with no attendance marked")}</label>
          <select id="setting-unmarked" className="finput" value={form.unmarked_day_rule} disabled={!canEdit} onChange={event => set({ unmarked_day_rule: event.target.value as EngineSettings["unmarked_day_rule"] })}>
            <option value="present">{t("Count as present")}</option>
            <option value="absent">{t("Count as absent")}</option>
          </select>
        </div>
        <div className="f">
          <label htmlFor="setting-rounding">{t("Net pay rounding")}</label>
          <select id="setting-rounding" className="finput" value={form.net_pay_rounding} disabled={!canEdit} onChange={event => set({ net_pay_rounding: event.target.value as EngineSettings["net_pay_rounding"] })}>
            <option value="nearest">{t("Nearest rupee")}</option>
            <option value="up">{t("Round up")}</option>
            <option value="down">{t("Round down")}</option>
            <option value="none">{t("No rounding")}</option>
          </select>
        </div>
        <div className="f">
          <label htmlFor="setting-formula-rounding">{t("Rounding of halves")}</label>
          <select id="setting-formula-rounding" className="finput" value={form.formula_rounding} disabled={!canEdit} onChange={event => set({ formula_rounding: event.target.value as EngineSettings["formula_rounding"] })}>
            <option value="half_up">{t("Half up (2.5 becomes 3)")}</option>
            <option value="half_even">{t("Half even (2.5 becomes 2)")}</option>
          </select>
          <span className="hint">{t("Used by round() in formulas and by each component's own rounding.")}</span>
        </div>
      </div>
      <label className="chkline"><input type="checkbox" checked={form.include_holidays_in_total_working_days} disabled={!canEdit} onChange={event => set({ include_holidays_in_total_working_days: event.target.checked })} />{t("Count holidays as working days")}</label>
      <label className="chkline"><input type="checkbox" checked={form.email_salary_slip_to_employee} disabled={!canEdit} onChange={event => set({ email_salary_slip_to_employee: event.target.checked })} />{t("Email each salary slip to the employee")}</label>
      <label className="chkline"><input type="checkbox" checked={form.password_protect_slip_pdf} disabled={!canEdit} onChange={event => set({ password_protect_slip_pdf: event.target.checked })} />{t("Password-protect the slip PDF")}</label>
      {form.password_protect_slip_pdf && (
        <div className="f" style={{ maxWidth: 420 }}>
          <label htmlFor="setting-password-pattern">{t("Password pattern")}</label>
          <input id="setting-password-pattern" className="finput" value={form.slip_password_pattern} disabled={!canEdit} placeholder="{pan_first5}{birth_year}"
            onChange={event => set({ slip_password_pattern: event.target.value })} />
          <span className="hint">{t("Built for each employee from parts of their record, for example the first five letters of the PAN and the birth year.")}</span>
        </div>
      )}
      <div className="sechead">{t("ACCOUNTING")}</div>
      <label className="chkline"><input type="checkbox" checked={form.accounting_enabled} disabled={!canEdit} onChange={event => set({ accounting_enabled: event.target.checked })} />{t("Post the accrual journal when a payroll entry is submitted")}</label>
      <div className="g2">
        <div className="f"><label htmlFor="setting-payable">{t("Payroll Payable account")}</label>
          <input id="setting-payable" className="finput" value={form.payroll_payable_account} disabled={!canEdit} maxLength={40} onChange={event => set({ payroll_payable_account: event.target.value })} /></div>
        <div className="f"><label htmlFor="setting-bank-account">{t("Bank account")}</label>
          <input id="setting-bank-account" className="finput" value={form.bank_account_code} disabled={!canEdit} maxLength={40} onChange={event => set({ bank_account_code: event.target.value })} /></div>
        <div className="f"><label htmlFor="setting-rounding-account">{t("Rounding account")}</label>
          <input id="setting-rounding-account" className="finput" value={form.rounding_account_code} disabled={!canEdit} maxLength={40} onChange={event => set({ rounding_account_code: event.target.value })} /></div>
        <div className="f"><label htmlFor="setting-group">{t("Group journal lines")}</label>
          <select id="setting-group" className="finput" value={form.journal_group_by} disabled={!canEdit} onChange={event => set({ journal_group_by: event.target.value as EngineSettings["journal_group_by"] })}>
            <option value="none">{t("No grouping")}</option><option value="department">{t("By department")}</option><option value="branch">{t("By branch")}</option></select></div>
      </div>
      {canEdit && (
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <button className="btn btn-filled" type="button" onClick={save} disabled={isSending}>{isSending ? t("Saving…") : t("Save settings")}</button>
          {notice && <span className="hint">{notice}</span>}
        </div>
      )}
    </div>
  );
}
