"use client";

import { useState } from "react";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import Modal from "@/components/Modal";
import type { SalaryComponent } from "@/types/payroll";
import {
  BASELINE_EFFECTIVE_FROM,
  CALCULATION_OPTIONS,
  Field,
  ModalError,
  ReleasedPayrollNote,
  VALUE_FREE_CALCULATIONS,
  WAGE_TREATMENT_OPTIONS,
  componentValueLabel,
  componentValueProblem,
  isEngineNamedComponent,
  serverMessage,
} from "./salaryComponentFormParts";

interface EditSalaryComponentModalProps {
  structureId: string;
  component: SalaryComponent;
  /** Start of the next payroll cycle (YYYY-MM-DD): the date offered for a component in force since before payroll. */
  nextCycleDate: string;
  /** Last day of payroll already sent to employees or paid ("" when none yet). */
  releasedUntil: string;
  onClose: () => void;
  /** Called after the change is saved, with the date it takes effect. */
  onSaved: (effectiveFrom: string) => void;
}

interface EditForm {
  name: string;
  calculation_type: SalaryComponent["calculation_type"];
  value: string;
  is_taxable: boolean;
  wage_treatment: NonNullable<SalaryComponent["wage_treatment"]>;
  effective_from: string;
}

const INPUT_CLASS = "w-full rounded-lg border border-[var(--outline-v)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--info)]";

export default function EditSalaryComponentModal({
  structureId, component, nextCycleDate, releasedUntil, onClose, onSaved,
}: EditSalaryComponentModalProps) {
  const t = useT();
  // The row shows the component's latest change, and this dialog edits it: the date field starts at that change's own
  // date, and a new date moves the change there (its old settings are not kept until then), so payroll uses these
  // settings from the date picked. A component in force since before any payroll (the baseline) has no date to show:
  // the edit starts on the date picked, the next payroll cycle unless changed, and the baseline applies until then.
  const currentDate = component.effective_from;
  const isDatedChange = currentDate > BASELINE_EFFECTIVE_FROM;
  const initialDate = isDatedChange ? currentDate : nextCycleDate;
  const [form, setForm] = useState<EditForm>(() => ({
    name: component.name,
    calculation_type: component.calculation_type,
    value: String(Number(component.value)),
    is_taxable: component.is_taxable,
    wage_treatment: component.wage_treatment ?? "",
    effective_from: initialDate,
  }));
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const isNameLocked = isEngineNamedComponent(component.name);
  const isValueUsed = !VALUE_FREE_CALCULATIONS.includes(form.calculation_type);
  const settingsChanged = form.name.trim() !== component.name
    || form.calculation_type !== component.calculation_type
    || (isValueUsed && Number(form.value) !== Number(component.value))
    || form.is_taxable !== component.is_taxable
    || form.wage_treatment !== (component.wage_treatment ?? "");
  const isDeduction = component.component_type === "deduction";
  const newDate = form.effective_from;
  const hasChanges = settingsChanged || newDate !== initialDate;
  // Payroll changes from the earlier of the two dates: a change moved later stops applying from its old date. Inside
  // released payroll that gets the warning that issued payslips stay as they are.
  const changedFrom = isDatedChange && currentDate < newDate ? currentDate : newDate;
  const canSave = !saving && form.name.trim() !== "" && newDate !== "";

  function update(changes: Partial<EditForm>) {
    setForm(previous => ({ ...previous, ...changes }));
    setProblem(null);
  }

  async function save() {
    const valueProblem = componentValueProblem(form.calculation_type, form.value);
    if (valueProblem) { setProblem(t(valueProblem)); return; }
    setSaving(true);
    try {
      await clientApi.put(API.payroll.component(structureId, component.id), {
        name: form.name.trim(),
        calculation_type: form.calculation_type,
        value: isValueUsed ? form.value : "0",
        is_taxable: form.is_taxable,
        wage_treatment: isDeduction ? "" : form.wage_treatment,
        effective_from: newDate,
        // This edit takes the place of the change the row shows, moved to the new date when the date was changed
        // (keep_current_settings left out: the old settings do not stay in force until then).
        replaces_effective_from: currentDate,
      });
      onSaved(newDate);
    } catch (err: unknown) {
      setProblem(serverMessage(err, t("Could not schedule this component change.")));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={<><i className="ti ti-pencil" style={{ marginRight: 8, color: "var(--primary)" }} />{t("Edit {name}", { name: component.name })}</>}
      onClose={onClose}
      closeDisabled={saving}
      maxWidth={560}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={saving}>{t("Cancel")}</button>
          <button className="btn btn-filled" onClick={save} disabled={!canSave}>
            {saving ? t("Saving…") : t("Save changes")}
          </button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <ModalError text={problem} />
        <Field label={t("Component Name")} required>
          <input
            type="text"
            maxLength={100}
            value={form.name}
            onChange={event => update({ name: event.target.value })}
            disabled={isNameLocked}
            className={`${INPUT_CLASS} disabled:bg-[var(--bg-mid)] disabled:text-[var(--outline)]`}
          />
          {isNameLocked && (
            <p className="text-[11px] text-[var(--on-variant)] mt-1">
              {t("This name is used by the payroll calculation and cannot be changed.")}
            </p>
          )}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("Calculation")}>
            <select
              value={form.calculation_type}
              onChange={event => update({
                // Safe: the only options are CALCULATION_OPTIONS' values.
                calculation_type: event.target.value as EditForm["calculation_type"],
              })}
              className={`${INPUT_CLASS} field-select`}
            >
              {CALCULATION_OPTIONS.map(option => (
                <option key={option.value} value={option.value}>{t(option.label)}</option>
              ))}
            </select>
          </Field>
          <Field label={t(componentValueLabel(form.calculation_type))} required={isValueUsed}>
            <input
              type="number"
              step="0.01"
              min={0}
              value={isValueUsed ? form.value : ""}
              onChange={event => update({ value: event.target.value })}
              disabled={!isValueUsed}
              className={`${INPUT_CLASS} disabled:bg-[var(--bg-mid)] disabled:text-[var(--outline)]`}
            />
          </Field>
        </div>
        <Field label={t("Effective from")}>
          <DateInput
            value={newDate}
            onChange={iso => update({ effective_from: iso })}
            className={INPUT_CLASS}
          />
          <span className="text-[11px] text-[var(--on-variant)]">
            {/* The engine takes a cycle's components as they stand on its first day, so a date inside a cycle counts
                from the next one. */}
            {t("Payroll uses these settings from the first payroll cycle that starts on or after this date.")}{" "}
            {t("Next payroll cycle starts on {date}.", { date: nextCycleDate })}
          </span>
          <ReleasedPayrollNote
            date={hasChanges ? changedFrom : ""}
            releasedUntil={releasedUntil}
            text={t("Payroll up to {date} has already been released; those payslips stay as issued. Recompute any open payroll to use this change.", { date: releasedUntil })}
          />
        </Field>
        {!isDeduction && (
          <Field label={t("Statutory wages (PF, ESI, gratuity)")}>
            <select
              value={form.wage_treatment}
              // Safe: the only options are WAGE_TREATMENT_OPTIONS' values.
              onChange={event => update({ wage_treatment: event.target.value as EditForm["wage_treatment"] })}
              className={`${INPUT_CLASS} field-select`}
            >
              {WAGE_TREATMENT_OPTIONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
            </select>
          </Field>
        )}
        <label className="flex items-center gap-2 py-1 text-[13px] text-[var(--on-bg)] cursor-pointer">
          <input
            type="checkbox"
            checked={form.is_taxable}
            onChange={event => update({ is_taxable: event.target.checked })}
            className="rounded"
          />
          {t("Taxable")}
        </label>
        <p className="text-[12px] leading-relaxed text-[var(--on-variant)]">
          {t("Changes to {name} apply to {count} employee(s) from the selected date. Issued payslips are not recalculated.", {
            name: component.name,
            count: component.affected_employee_count,
          })}
        </p>
      </div>
    </Modal>
  );
}
