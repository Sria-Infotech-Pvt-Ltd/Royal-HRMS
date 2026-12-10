"use client";

// The written reason an admin gives when a settings change turns a check off (kept in the audit log). Shown by the
// in-app switch cards only while the unsaved change lowers a protection; required then (useAdminSwitches.save refuses
// to send without it, and so does the server).
import { useT } from "@/hooks/useI18n";
import { SWITCH_REASON_MAX_LENGTH } from "@/lib/adminSwitchReasonRules";

interface SwitchChangeReasonFieldProps {
  id: string;
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
}

export default function SwitchChangeReasonField({ id, value, onChange, disabled = false }: SwitchChangeReasonFieldProps) {
  const t = useT();
  const isMissing = value.trim() === "";
  return (
    <div className="field-group" style={{ paddingTop: 12 }}>
      <label className="field-label" htmlFor={id}>
        {t("Reason for turning this check off")} <span style={{ color: "var(--error)" }}>*</span>
      </label>
      <textarea
        id={id} className={`field-input${isMissing ? " field-error" : ""}`} rows={2} value={value}
        maxLength={SWITCH_REASON_MAX_LENGTH} disabled={disabled} required aria-required="true"
        onChange={event => onChange(event.target.value)}
        placeholder={t("Why is this check being turned off?")}
      />
      <span style={{ fontSize: 12, color: "var(--on-variant)", display: "block", marginTop: 4 }}>
        {t("Required. Saved with the change in the audit log.")}
      </span>
    </div>
  );
}
