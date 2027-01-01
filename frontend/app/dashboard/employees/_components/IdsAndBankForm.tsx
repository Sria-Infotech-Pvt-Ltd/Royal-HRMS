"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useIdsAndBankSave } from "@/hooks/useIdsAndBankSave";
import type { IfscBankInfo } from "@/hooks/useIfscLookup";
import { changedFields, formProblems, isOnRecord, startForm, type IdsBankForm } from "@/lib/idsBankFields";
import type { IdsAndBankRecord, IdsBankField } from "@/types/idsAndBank";
import { AccountFields, IdFields } from "./IdsBankFormFields";

interface Props {
  employeeCode: string;
  record: IdsAndBankRecord;
  /** The signed-in person's own record. */
  isOwn: boolean;
  onSaved: () => void;
  onCancel: () => void;
}

/** The card while it is edited. HR cannot edit the bank details while a change the employee asked for earlier is undecided: approving it
 * later would put the employee's values over theirs. When the employee saves new ones, that earlier request ends. */
export default function IdsAndBankForm({ employeeCode, record, isOwn, onSaved, onCancel }: Props) {
  const t = useT();
  const { save, isSaving, fieldErrors, error, clear } = useIdsAndBankSave(employeeCode, isOwn);
  const [form, setForm] = useState<IdsBankForm>(() => startForm(record));
  const [reason, setReason] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const changes = changedFields(record, form);
  const isBankLocked = !isOwn && record.bank_change_status === "pending";
  const isReplacing = Object.keys(changes).some(name => isOnRecord(record, name as IdsBankField));

  const set = (values: Partial<IdsBankForm>) => { setForm(held => ({ ...held, ...values })); setProblems({}); clear(); };
  const fillBank = ({ bank, branch }: IfscBankInfo) => setForm(held => ({ ...held, bank_name: bank || held.bank_name, bank_branch_name: branch || held.bank_branch_name }));
  const submit = async () => {
    const found = formProblems(record, form);
    setProblems(found);
    if (Object.keys(found).length > 0) return;
    if (await save(changes, reason)) onSaved();
  };
  const fields = { record, form, errors: { ...fieldErrors, ...problems }, isSaving, onChange: set };

  return (
    <form onSubmit={event => { event.preventDefault(); void submit(); }} noValidate>
      <IdFields {...fields} />
      <h5 style={{ margin: "18px 0 10px", fontSize: 12, fontWeight: 600 }}>{t("Salary bank account")}</h5>
      {isBankLocked && <p role="status" style={{ margin: "0 0 10px", fontSize: 12, color: "var(--warn)" }}>{t("Waiting for HR approval: {fields}", { fields: t("Bank details") })}</p>}
      <AccountFields {...fields} isLocked={isBankLocked} onBankFound={fillBank} />
      {!isOwn && isReplacing && <ReasonField value={reason} isSaving={isSaving} onChange={setReason} />}
      {error && <div className="alert alert-error" role="alert" style={{ marginTop: 12 }}>{error}</div>}
      <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
        <button type="submit" className="btn btn-filled" disabled={isSaving || Object.keys(changes).length === 0}>{isSaving ? t("Saving…") : t("Save")}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={isSaving}>{t("Cancel")}</button>
      </div>
    </form>
  );
}

function ReasonField({ value, isSaving, onChange }: { value: string; isSaving: boolean; onChange: (value: string) => void }) {
  const t = useT();
  return (
    <div className="field-group" style={{ margin: "14px 0 0" }}>
      <label className="field-label" htmlFor="ids-reason">{t("Reason for change")}</label>
      <input id="ids-reason" className="field-input" value={value} maxLength={300} disabled={isSaving} onChange={event => onChange(event.target.value)} />
      <small style={{ color: "var(--on-variant)" }}>{t("Needed when the detail was read from a document (at least 5 characters).")}</small>
    </div>
  );
}
