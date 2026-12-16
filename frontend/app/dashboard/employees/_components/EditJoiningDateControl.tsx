"use client";

// Inline correction of an employee's date of joining in the Employee directory panel, next to the date (as the Employee
// number has). Saved on the employee record, which refuses a date that overlaps an earlier employment and audits the change.
// Once onboarding is complete only a System Admin (settings.edit) may correct it; the server enforces that as well, the pencil
// is only hidden here. Payroll does not change this date: Salary Setup changes only a salary's Effective From.

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { formatDateSlash } from "@/lib/formatDate";

interface Props {
  employeeCode: string;
  /** ISO "YYYY-MM-DD", or "" when none is recorded. */
  dateOfJoining: string;
  /** Onboarding is complete: only a System Admin may correct the date. */
  isLocked: boolean;
  /** After a successful save: refresh what shows the date (the directory list, the audit trail). */
  onSaved?: () => void;
}

export default function EditJoiningDateControl({ employeeCode, dateOfJoining, isLocked, onSaved }: Props) {
  const t = useT();
  const canEditEmployees = usePermission("employees.edit");
  const isSystemAdmin = usePermission("settings.edit");
  const [savedDate, setSavedDate] = useState<string | null>(null);   // shown until the panel is reopened with fresh data
  const [value, setValue] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const shownDate = savedDate ?? dateOfJoining;
  const canCorrect = !!employeeCode && canEditEmployees && (!isLocked || isSystemAdmin);
  if (!canCorrect) return <>{(formatDateSlash(shownDate) || "—")}</>;

  if (!isEditing) {
    return (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
        {(formatDateSlash(shownDate) || "—")}
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          style={{ padding: "2px 6px" }}
          title={t("Edit")}
          aria-label={`${t("Edit")} — ${t("Date of joining")}`}
          onClick={() => { setValue(shownDate); setError(null); setIsEditing(true); }}
        >
          <i className="ti ti-edit" />
        </button>
      </span>
    );
  }

  async function save() {
    if (!value) { setError(t("Joining date missing")); return; }
    if (value === shownDate) { setIsEditing(false); return; }
    setIsSaving(true);
    setError(null);
    try {
      await clientApi.patch(API.employees.detail(employeeCode), { date_of_joining: value });
      setSavedDate(value);
      setIsEditing(false);
      onSaved?.();
    } catch (err: unknown) {
      const reason = (err as { message?: unknown } | null)?.message;   // clientApi's normalised error shape
      setError(typeof reason === "string" && reason ? reason : t("Something went wrong. Please try again."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
      <DateInput className="field-input" value={value} onChange={setValue} style={{ width: 150 }} />
      <button className="btn btn-filled btn-sm" type="button" onClick={save} disabled={isSaving}>
        {isSaving ? t("Saving…") : t("Save")}
      </button>
      <button className="btn btn-ghost btn-sm" type="button" onClick={() => setIsEditing(false)} disabled={isSaving}>
        {t("Cancel")}
      </button>
      {error && <span className="field-error-msg" role="alert">{error}</span>}
    </span>
  );
}
