"use client";

// Create or change one salary component. The abbreviation is what formulas use (BASIC, HRA, PF ...) and cannot change
// after creation. A formula component is calculated from the formula; a fixed one uses the default amount.

import { useState } from "react";
import Modal from "@/components/Modal";
import FieldError from "@/components/shared/FieldError";
import { useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { SalaryComponent } from "@/types/payrollSetup";
import FormulaField from "./FormulaField";

interface ComponentEditorProps {
  component: SalaryComponent | null;
  knownAbbreviations: string[];
  canEdit: boolean;
  onClose: () => void;
  onSaved: () => void;
}

const FLAGS: { key: keyof SalaryComponent; label: string }[] = [
  { key: "depends_on_payment_days", label: "Depends on payment days (prorated)" },
  { key: "is_tax_applicable", label: "Taxable" },
  { key: "is_statistical", label: "Statistical (calculated, not added to totals)" },
  { key: "variable_based_on_taxable_salary", label: "This is the income tax component" },
  { key: "is_active", label: "Active" },
];

export default function ComponentEditor({ component, knownAbbreviations, canEdit, onClose, onSaved }: ComponentEditorProps) {
  const t = useT();
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState<Partial<SalaryComponent>>(component ?? {
    abbreviation: "", name: "", type: "earning", calculation_method: "formula", formula: "", condition: "", default_amount: null,
    depends_on_payment_days: true, is_tax_applicable: true, is_statistical: false, variable_based_on_taxable_salary: false, is_active: true,
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const set = (patch: Partial<SalaryComponent>) => setForm(previous => ({ ...previous, ...patch }));
  const others = knownAbbreviations.filter(code => code !== form.abbreviation);

  async function save() {
    const result = component
      ? await send<SalaryComponent>("patch", API.payroll.setup.component(component.id), form)
      : await send<SalaryComponent>("post", API.payroll.setup.components, form);
    if (result.ok) { onSaved(); onClose(); return; }
    setErrors(result.fieldErrors);
    setMessage(result.message);
  }

  return (
    <Modal
      title={<div className="text-[18px] font-bold">{component ? t("Salary component") : t("New salary component")}</div>}
      onClose={onClose} maxWidth={680} closeDisabled={isSending}
      footer={
        <>
          <button className="btn btn-ghost" type="button" onClick={onClose} disabled={isSending}>{t("Close")}</button>
          {canEdit && <button className="btn btn-filled" type="button" onClick={save} disabled={isSending}>{isSending ? t("Saving…") : t("Save")}</button>}
        </>
      }
    >
      <div style={{ display: "grid", gap: 14 }}>
        {message && <div className="alert alert-error" role="alert">{message}</div>}
        <div className="g2">
          <div className="f">
            <label htmlFor="component-abbreviation">{t("Abbreviation")} <span className="req">*</span></label>
            <input id="component-abbreviation" className="finput" value={form.abbreviation ?? ""} disabled={Boolean(component) || !canEdit}
              onChange={event => set({ abbreviation: event.target.value.toUpperCase() })} placeholder="BASIC" />
            <FieldError message={errors.abbreviation} />
          </div>
          <div className="f">
            <label htmlFor="component-name">{t("Name")} <span className="req">*</span></label>
            <input id="component-name" className="finput" value={form.name ?? ""} disabled={!canEdit} onChange={event => set({ name: event.target.value })} />
            <FieldError message={errors.name} />
          </div>
          <div className="f">
            <label htmlFor="component-type">{t("Type")}</label>
            <select id="component-type" className="finput" value={form.type} disabled={!canEdit} onChange={event => set({ type: event.target.value as SalaryComponent["type"] })}>
              <option value="earning">{t("Earning")}</option>
              <option value="deduction">{t("Deduction")}</option>
            </select>
          </div>
          <div className="f">
            <label htmlFor="component-method">{t("Amount")}</label>
            <select id="component-method" className="finput" value={form.calculation_method} disabled={!canEdit}
              onChange={event => set({ calculation_method: event.target.value as SalaryComponent["calculation_method"] })}>
              <option value="formula">{t("Based on a formula")}</option>
              <option value="fixed">{t("Fixed amount")}</option>
            </select>
          </div>
        </div>
        {form.calculation_method === "formula" ? (
          <FormulaField id="component-formula" label={t("Formula")} value={form.formula ?? ""} onChange={formula => set({ formula })}
            known={others} disabled={!canEdit} placeholder="base * 0.5"
            hint={t("You can use base, variable, payment_days, total_working_days and the abbreviations of components calculated before this one.")} />
        ) : (
          <div className="f">
            <label htmlFor="component-amount">{t("Default amount")}</label>
            <input id="component-amount" className="finput" inputMode="decimal" value={form.default_amount ?? ""} disabled={!canEdit}
              onChange={event => set({ default_amount: event.target.value || null })} />
          </div>
        )}
        <FieldError message={errors.formula} />
        <FormulaField id="component-condition" label={t("Condition (optional)")} value={form.condition ?? ""} onChange={condition => set({ condition })}
          known={others} disabled={!canEdit} placeholder='base > 21000' hint={t("When the condition is false for an employee, this component is 0 on their slip.")} />
        <div style={{ display: "grid", gap: 8 }}>
          {FLAGS.map(flag => (
            <label key={flag.key} className="chkline">
              <input type="checkbox" checked={Boolean(form[flag.key])} disabled={!canEdit} onChange={event => set({ [flag.key]: event.target.checked })} />
              {t(flag.label)}
            </label>
          ))}
        </div>
      </div>
    </Modal>
  );
}
