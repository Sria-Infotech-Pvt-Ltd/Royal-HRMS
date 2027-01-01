"use client";

// Contact details in Edit full record: Login ID, personal email, work email and mobile number. HR (employees.edit) can correct them;
// everyone else sees them read-only. The three addresses are separate. Changing the Login ID changes how the employee signs in, so it
// needs an explicit tick and the employee is notified.

import PhoneInput from "@/components/PhoneInput";
import { useT } from "@/hooks/useI18n";
import { isSameAddress, type ContactDraft } from "./editRecordContact";
import { EditField } from "./EditRecordFields";

interface EditRecordContactFieldsProps {
  canEdit: boolean;
  value: ContactDraft;
  /** As stored, to know whether the Login ID was changed. */
  saved: ContactDraft;
  isLoginChangeConfirmed: boolean;
  /** The server's messages, by its field name. */
  errors: Record<string, string>;
  onChange: (patch: Partial<ContactDraft>) => void;
  onLoginChangeConfirmed: (isConfirmed: boolean) => void;
}

export default function EditRecordContactFields({ canEdit, value, saved, isLoginChangeConfirmed, errors, onChange, onLoginChangeConfirmed }: EditRecordContactFieldsProps) {
  const t = useT();
  const tag = canEdit ? undefined : t("read-only");
  const email = (key: "loginEmail" | "personalEmail" | "workEmail", label: string) => (
    <input type="email" className={canEdit ? "finput" : "finput auto"} readOnly={!canEdit} value={value[key]} aria-label={label}
      onChange={event => onChange({ [key]: event.target.value })} />
  );
  return (
    <>
      <EditField label={t("Login ID")} tag={tag} hint={t("What the employee signs in with.")} error={errors.email}>
        {email("loginEmail", t("Login ID"))}
        {canEdit && !isSameAddress(value.loginEmail, saved.loginEmail) && (
          <label className="flex items-start gap-2 text-[11.5px] mt-1.5" style={{ color: "var(--on-variant)" }}>
            <input type="checkbox" checked={isLoginChangeConfirmed} className="mt-0.5" onChange={event => onLoginChangeConfirmed(event.target.checked)} />
            <span>{t("Changing the Login ID changes how the employee signs in. They will be notified at the old and the new address.")}</span>
          </label>
        )}
      </EditField>
      <EditField label={t("Personal email")} tag={tag} hint={t("The employee's own address. It does not change the Login ID.")} error={errors.personal_email}>
        {email("personalEmail", t("Personal email"))}
      </EditField>
      <EditField label={t("Work email")} tag={tag} hint={t("The company address, if there is one.")} error={errors.work_email}>
        {email("workEmail", t("Work email"))}
      </EditField>
      <EditField label={t("Mobile number")} tag={tag} error={errors.phone}>
        <PhoneInput value={value.mobileNumber} onChange={canEdit ? mobileNumber => onChange({ mobileNumber }) : () => {}} placeholder="90000 00000" inputClassName="finput" />
      </EditField>
    </>
  );
}
