"use client";

import { useState } from "react";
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
  componentValueProblem,
  isEngineNamedComponent,
  isInReleasedPayroll,
  serverMessage,
} from "./salaryComponentFormParts";

interface EditSalaryComponentModalProps {
  structureId: string;
  component: SalaryComponent;
  /** Start of the next payroll cycle (YYYY-MM-DD): the suggested date for a new change. */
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
  effective_from: string;
}

/** For a later date: move the shown change there, or keep its settings in effect until then. */
type LaterDateChoice = "move" | "keep";

const INPUT_CLASS = "w-full rounded-lg border border-[var(--outline-v)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--info)]";

export default function EditSalaryComponentModal({
  structureId, component, nextCycleDate, releasedUntil, onClose, onSaved,
}: EditSalaryComponentModalProps) {
  const t = useT();
  // The date of the change this row shows. Not yet released, it is the date being edited (moved earlier or later);
  // a released or baseline date is history, so the suggestion is a new change from the next payroll cycle.
  const currentDate = component.effective_from;
  const isDatedChange = currentDate > BASELINE_EFFECTIVE_FROM;
  const isPendingChange = isDatedChange && !isInReleasedPayroll(currentDate, releasedUntil);
  const [form, setForm] = useState<EditForm>(() => ({
    name: component.name,
    calculation_type: component.calculation_type,
    value: String(Number(component.value)),
    is_taxable: component.is_taxable,
    effective_from: isPendingChange ? currentDate : nextCycleDate,
  }));
  const [laterDateChoice, setLaterDateChoice] = useState<LaterDateChoice | null>(null);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const isNameLocked = isEngineNamedComponent(component.name);
  const isValueUsed = !VALUE_FREE_CALCULATIONS.includes(form.calculation_type);
  const settingsChanged = form.name.trim() !== component.name
    || form.calculation_type !== component.calculation_type
    || (isValueUsed && Number(form.value) !== Number(component.value))
    || form.is_taxable !== component.is_taxable;
  const newDate = form.effective_from;
  const isLaterDate = isDatedChange && newDate !== "" && newDate > currentDate;
  const isEarlierDate = isDatedChange && newDate !== "" && newDate < currentDate;
  // Only the date of a change not yet released moved later: the person is moving it. Settings changed too, or
  // released history: keep the current settings until the new date.
  const effectiveChoice: LaterDateChoice = laterDateChoice ?? (isPendingChange && !settingsChanged ? "move" : "keep");
  const laterDateOptions: { choice: LaterDateChoice; label: string }[] = [
    { choice: "move", label: t("Move the change from {old} to {new}.", { old: currentDate, new: newDate }) },
    { choice: "keep", label: t("Keep the settings from {old} until {new}, then use these.", { old: currentDate, new: newDate }) },
  ];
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
        effective_from: newDate,
        // This edit takes the place of the change the row shows, so the table shows what was saved.
        replaces_effective_from: currentDate,
        keep_current_settings: isLaterDate && effectiveChoice === "keep",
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
          <Field label={form.calculation_type === "fixed" ? t("Amount (₹)") : t("Percentage (%)")} required={isValueUsed}>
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
          <input
            type="date"
            value={newDate}
            onChange={event => update({ effective_from: event.target.value })}
            className={INPUT_CLASS}
          />
          <span className="text-[11px] text-[var(--on-variant)]">
            {t("You can pick any earlier or later date.")}{" "}
            {t("Next payroll cycle starts on {date}.", { date: nextCycleDate })}
          </span>
          {isEarlierDate && (
            <p className="mt-1.5 text-[11px] text-[var(--on-variant)]">
              {t("This replaces the change dated {date}.", { date: currentDate })}
            </p>
          )}
          {isLaterDate && (
            <div role="radiogroup" aria-label={t("Effective from")} className="mt-2 flex flex-col gap-1.5 rounded-lg border border-[var(--outline-v)] p-2.5">
              {laterDateOptions.map(({ choice, label }) => (
                <label key={choice} className="flex items-start gap-2 text-[12px] text-[var(--on-bg)] cursor-pointer">
                  <input
                    type="radio"
                    name="later-date-choice"
                    checked={effectiveChoice === choice}
                    onChange={() => setLaterDateChoice(choice)}
                    className="mt-0.5"
                  />
                  {label}
                </label>
              ))}
            </div>
          )}
          <ReleasedPayrollNote
            date={newDate}
            releasedUntil={releasedUntil}
            text={t("Payroll up to {date} has already been released; those payslips stay as issued. Recompute any open payroll to use this change.", { date: releasedUntil })}
          />
        </Field>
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
