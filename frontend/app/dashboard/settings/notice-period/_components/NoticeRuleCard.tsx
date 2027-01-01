"use client";

import { useState } from "react";
import FieldError from "@/components/shared/FieldError";
import { useToast } from "@/components/ToastProvider";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import clientApi from "@/lib/clientApi";

export interface NoticeRule {
  probation_notice_days: number;
  confirmed_notice_days: number;
  /** False until the database has the table for these settings; the message then says so. */
  is_ready: boolean;
  waiting_message: string;
}

type DayField = "probation_notice_days" | "confirmed_notice_days";

export default function NoticeRuleCard({ rule, onSaved }: { rule: NoticeRule; onSaved: () => void }) {
  const t = useT();
  const { showToast } = useToast();
  const canEdit = usePermission("settings.edit") && rule.is_ready;
  const [days, setDays] = useState<Record<DayField, string>>({
    probation_notice_days: String(rule.probation_notice_days), confirmed_notice_days: String(rule.confirmed_notice_days),
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [isSaving, setIsSaving] = useState(false);

  async function save() {
    setIsSaving(true);
    setErrors({});
    try {
      await clientApi.put(API.employees.noticeRule, days);
      showToast(t("Notice period saved."), "success");
      onSaved();
    } catch (err: unknown) {
      const { message, fieldErrors } = parseApiError(err, t("Something went wrong. Please try again."));
      setErrors(fieldErrors);
      if (Object.keys(fieldErrors).length === 0) showToast(message, "error");
    } finally {
      setIsSaving(false);
    }
  }

  const dayField = (key: DayField, label: string, hint: string) => (
    <div className="field-group">
      <label className="field-label" htmlFor={key}>{label}</label>
      <input id={key} type="number" min={0} max={365} className="field-input" value={days[key]} readOnly={!canEdit}
        onChange={event => setDays(held => ({ ...held, [key]: event.target.value }))} />
      <FieldError message={errors[key]} />
      <p style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>{hint}</p>
    </div>
  );
  return (
    <div className="card" style={{ padding: 24 }}>
      {rule.waiting_message && <div className="alert alert-info mb-16" role="status"><i className="ti ti-info-circle" aria-hidden="true" /> {rule.waiting_message}</div>}
      <div className="form-row cols-2 mb-16">
        {dayField("probation_notice_days", t("During probation (days)"), t("Applies to everybody who is still on probation."))}
        {dayField("confirmed_notice_days", t("After confirmation (days)"), t("Applies when no other number was agreed on the employee's record."))}
      </div>
      <p style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("This is the notice period only. How long probation lasts is set for each employee. Resignations already filed keep their notice.")}</p>
      {canEdit && (
        <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 16 }}>
          <button type="button" className="btn btn-filled" onClick={save} disabled={isSaving}>{isSaving ? t("Saving…") : t("Save")}</button>
        </div>
      )}
    </div>
  );
}
