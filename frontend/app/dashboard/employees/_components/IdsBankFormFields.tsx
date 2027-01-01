"use client";

import type { ReactNode } from "react";
import IfscInput from "@/components/bank/IfscInput";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import type { IfscBankInfo } from "@/hooks/useIfscLookup";
import { FIELD_LABELS, ID_FIELDS, hiddenValue, type FormField, type IdsBankForm } from "@/lib/idsBankFields";
import { NUMBER_RULES } from "@/lib/statutoryNumbers";
import type { IdField, IdsAndBankRecord, IdsBankField } from "@/types/idsAndBank";

/** What both halves of the form (government IDs, salary account) work with. */
interface FieldsProps {
  record: IdsAndBankRecord;
  form: IdsBankForm;
  errors: Record<string, string>;
  isSaving: boolean;
  onChange: (values: Partial<IdsBankForm>) => void;
}

const GRID = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 } as const;
const ACCOUNT_TYPES = [{ value: "savings", label: "Savings" }, { value: "current", label: "Current" }] as const;
const digitsOnly = (raw: string): string => raw.replace(/\D/g, "");

interface BoxRules { maxLength: number; placeholder?: string; clean?: (raw: string) => string; isNumeric?: boolean }

const ID_RULES: Record<IdField, BoxRules> = {
  pan_number: NUMBER_RULES.pan_number, aadhaar_number: NUMBER_RULES.aadhaar_number, passport_number: NUMBER_RULES.passport_number,
  uan_number: NUMBER_RULES.uan_number, name_as_per_aadhar: { maxLength: 150 }, esi_number: { maxLength: 10, clean: digitsOnly, isNumeric: true },
};
const ACCOUNT_RULES: BoxRules = { maxLength: NUMBER_RULES.account_number.maxLength, clean: digitsOnly, isNumeric: true };

function Labelled({ name, label, hint, error, children }: { name: FormField; label: string; hint?: string; error?: string; children: ReactNode }) {
  return (
    <div className="field-group" style={{ margin: 0 }}>
      <label className="field-label" htmlFor={`ids-${name}`}>{label}</label>
      {children}
      {hint && <small style={{ color: "var(--on-variant)" }}>{hint}</small>}
      <FieldError message={error} />
    </div>
  );
}

function TextBox({ name, rules, isLocked, form, isSaving, onChange }: Pick<FieldsProps, "form" | "isSaving" | "onChange"> & { name: FormField; rules: BoxRules; isLocked?: boolean }) {
  return (
    <input id={`ids-${name}`} className="field-input" value={form[name]} maxLength={rules.maxLength} disabled={isLocked || isSaving} autoComplete="off"
      placeholder={rules.placeholder} inputMode={rules.isNumeric ? "numeric" : undefined}
      onChange={event => onChange({ [name]: rules.clean ? rules.clean(event.target.value) : event.target.value })} />
  );
}

/** A number on record is never shown in its box: the box is empty and this says what stays when it is left so. */
function useKeepHint(record: IdsAndBankRecord) {
  const t = useT();
  return (name: IdsBankField) => (hiddenValue(record, name) ? t("Leave empty to keep {value}", { value: hiddenValue(record, name) }) : undefined);
}

export function IdFields(fields: FieldsProps) {
  const t = useT();
  const keepHint = useKeepHint(fields.record);
  return (
    <div style={GRID}>
      {ID_FIELDS.map(name => (
        <Labelled key={name} name={name} label={t(FIELD_LABELS[name])} hint={keepHint(name)} error={fields.errors[name]}>
          <TextBox {...fields} name={name} rules={ID_RULES[name]} />
        </Labelled>
      ))}
    </div>
  );
}

/** `isLocked`: HR first decides the change the employee asked for. */
export function AccountFields({ isLocked, onBankFound, ...fields }: FieldsProps & { isLocked: boolean; onBankFound: (bank: IfscBankInfo) => void }) {
  const t = useT();
  const keepHint = useKeepHint(fields.record);
  const { record, form, errors, isSaving, onChange } = fields;
  const textField = (name: FormField, label: string, rules: BoxRules, hint?: string) => (
    <Labelled name={name} label={t(label)} hint={hint} error={errors[name]}><TextBox {...fields} name={name} rules={rules} isLocked={isLocked} /></Labelled>
  );
  return (
    <div style={GRID}>
      {textField("account_number", "Bank account", ACCOUNT_RULES, keepHint("account_number"))}
      {form.account_number !== "" && textField("account_number_again", "Confirm account number", ACCOUNT_RULES)}
      <Labelled name="ifsc_code" label={t("IFSC")} hint={keepHint("ifsc_code")} error={errors.ifsc_code}>
        <IfscInput id="ids-ifsc_code" value={form.ifsc_code} disabled={isLocked || isSaving} onChange={code => onChange({ ifsc_code: code })} onFound={onBankFound} />
      </Labelled>
      {textField("bank_name", "Bank name", { maxLength: 200 })}
      {textField("bank_branch_name", "Bank branch", { maxLength: 200 })}
      {textField("account_holder_name", "Account holder name", { maxLength: 150 })}
      <Labelled name="account_type" label={t("Account type")} error={errors.account_type}>
        <select id="ids-account_type" className="field-input field-select" value={form.account_type} disabled={isLocked || isSaving} onChange={event => onChange({ account_type: event.target.value })}>
          {!record.account_type && <option value="">{t("Select…")}</option>}
          {ACCOUNT_TYPES.map(type => <option key={type.value} value={type.value}>{t(type.label)}</option>)}
        </select>
      </Labelled>
    </div>
  );
}
