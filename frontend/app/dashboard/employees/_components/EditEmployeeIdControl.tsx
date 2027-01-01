"use client";

// The Employee ID on the employee record. While onboarding is still open, somebody with settings.edit may correct a wrongly given ID
// (unique, and inside the 90-series for permanent employees; other types are only warned about). Once onboarding is complete the ID is
// permanent for everyone: the server refuses a change, and no pencil is offered here.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";

interface Props { employeeId: string; /** Onboarding is complete. */ isLocked: boolean }

export default function EditEmployeeIdControl({ employeeId, isLocked }: Props) {
  const t = useT();
  const canEditId = usePermission("settings.edit");
  const [isEditing, setIsEditing] = useState(false);
  const [value, setValue] = useState(employeeId);
  const [isSaving, setIsSaving] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);

  if (!canEditId || !employeeId || isLocked) return <>{employeeId || "—"}</>;

  if (!isEditing) {
    return (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
        {employeeId}
        <button type="button" className="btn btn-ghost btn-sm" style={{ padding: "2px 6px" }} title={t("Correct this employee's ID")} aria-label={t("Correct this employee's ID")}
          onClick={() => { setValue(employeeId); setFieldError(null); setIsEditing(true); }}>
          <i className="ti ti-edit" aria-hidden="true" />
        </button>
      </span>
    );
  }

  async function save() {
    setIsSaving(true);
    setFieldError(null);
    try {
      const { data } = await clientApi.patch<{ message: string }>(API.employees.detail(employeeId), { employee_id: value.trim() });
      if (data.message?.toLowerCase().includes("outside")) window.alert(data.message);
      // A full page load: every part of the screen asks for this employee by ID, so a partial refresh would go on using the old one.
      window.location.href = `/dashboard/employees/${value.trim()}`;
    } catch (err: unknown) {
      const { message, fieldErrors } = parseApiError(err, t("Could not save this ID."));
      setFieldError(fieldErrors.employee_id ?? message);
      setIsSaving(false);
    }
  }

  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <input className="field-input" value={value} onChange={event => setValue(event.target.value)} maxLength={8} autoFocus
        style={{ width: 110, fontFamily: "Menlo, Consolas, monospace" }} aria-label={t("Employee ID")} />
      <button className="btn btn-filled btn-sm" type="button" onClick={save} disabled={isSaving}>{isSaving ? t("Saving…") : t("Save")}</button>
      <button className="btn btn-ghost btn-sm" type="button" onClick={() => setIsEditing(false)} disabled={isSaving}>{t("Cancel")}</button>
      {fieldError && <span className="field-error-msg" role="alert">{fieldError}</span>}
    </span>
  );
}
