"use client";

// Assign / update one employee's annual CTC and whether payroll includes them (Status). Empty or non-positive CTC input is
// refused with a message (never silently), and the server says "no change" when the salary is already what is being saved.
// Changing only the Status saves just that, so someone with no salary can be marked inactive without entering a CTC.
// The date of joining is not changed here: it belongs to the employee record (Employee directory).

import { useState } from "react";
import Modal from "@/components/Modal";
import DateInput from "@/components/shared/DateInput";
import type { SalaryStructureListItem } from "@/types/payroll";
import type { SalaryEditChanges, SalarySetupRow } from "@/types/salarySetup";
import { formatDate } from "@/lib/formatDate";
import { useT } from "@/hooks/useI18n";
import { useCtcPreview } from "@/hooks/useCtcPreview";
import { useVisiblePayLines } from "@/hooks/useVisiblePayLines";
import CtcBreakdownPreview from "./CtcBreakdownPreview";

interface Props {
  employee: SalarySetupRow;
  structures: SalaryStructureListItem[];
  /** Shows the Status (payroll active / inactive) field; false when the viewer may not change it. */
  canChangePayrollStatus: boolean;
  onClose: () => void;
  /** Throws a readable error to show in the dialog; resolves when the changes are saved. */
  onSave: (changes: SalaryEditChanges) => Promise<void>;
}

const formatRupees = (amount: number | string) => `₹${Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;
const wholeRupees = (amount: string | undefined) => (amount ? String(Math.round(Number(amount))) : "");

interface Form { annualCtc: string; variablePay: string; effectiveFrom: string; structure: string; isPayrollActive: boolean }

export default function SalaryAssignModal({ employee, structures, canChangePayrollStatus, onClose, onSave }: Props) {
  const t = useT();
  const current = employee.salary;
  const [form, setForm] = useState<Form>({
    annualCtc: wholeRupees(current?.annual_ctc),
    variablePay: Number(current?.annual_variable_pay ?? 0) > 0 ? wholeRupees(current?.annual_variable_pay) : "",
    effectiveFrom: current?.effective_from ?? new Date().toISOString().split("T")[0],
    structure: current?.salary_structure ?? "",
    isPayrollActive: employee.payroll_active,
  });
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { annualCtc, variablePay, effectiveFrom, structure, isPayrollActive } = form;
  const setField = <K extends keyof Form>(key: K, value: Form[K]) => setForm(prev => ({ ...prev, [key]: value }));
  const ctcPreview = useCtcPreview({
    employeeId: employee.uuid, annualCtc, annualVariablePay: variablePay, effectiveFrom, structureId: structure,
  });
  const visibleLineCodes = useVisiblePayLines();

  const isStatusChanged = isPayrollActive !== employee.payroll_active;
  const isVariableEdited = (Number(variablePay || 0)) !== Math.round(Number(current?.annual_variable_pay ?? 0));
  const isPayEdited = current
    ? annualCtc !== wholeRupees(current.annual_ctc) || structure !== (current.salary_structure ?? "") || isVariableEdited
    : annualCtc.trim() !== "";
  // Same pay on a different date corrects the current record's date. (Sent as a new salary, the server would answer
  // "no change": the same pay dated differently is not a new revision, so the date used to be silently dropped.)
  const isOnlyDateEdited = !!current && !isPayEdited && effectiveFrom !== current.effective_from;
  const isSalaryEdited = isPayEdited || isOnlyDateEdited;
  // A dialog where nothing changed still asks the server, which answers "no change" as before.
  const savesSalary = isSalaryEdited || !isStatusChanged;

  async function submit() {
    const unchangedSalary = { correctedEffectiveFrom: null, payrollActive: isStatusChanged ? isPayrollActive : null };
    if (!savesSalary) {
      await saveChanges({ ...unchangedSalary, salary: null });
      return;
    }
    if (!effectiveFrom) { setError(t("Choose the date this takes effect.")); return; }
    if (isOnlyDateEdited) {
      await saveChanges({ ...unchangedSalary, salary: null, correctedEffectiveFrom: effectiveFrom });
      return;
    }
    const amount = Number(annualCtc);
    if (annualCtc.trim() === "") { setError(t("Enter the annual CTC.")); return; }
    if (!Number.isFinite(amount) || amount <= 0) { setError(t("Annual CTC must be a number greater than 0.")); return; }
    const variable = Number(variablePay || 0);
    if (!Number.isFinite(variable) || variable < 0 || variable > amount) {
      setError(t("Annual variable pay must be between 0 and the annual CTC."));
      return;
    }
    await saveChanges({
      ...unchangedSalary,
      salary: {
        annual_ctc: annualCtc, annual_variable_pay: String(variable), effective_from: effectiveFrom,
        salary_structure: structure || null,
      },
    });
  }

  async function saveChanges(changes: SalaryEditChanges) {
    setError(null);
    setIsSaving(true);
    try {
      await onSave(changes);
    } catch (err: unknown) {
      setError((err as { message?: string })?.message || t("Failed to save the salary."));
      setIsSaving(false);
    }
  }

  return (
    <Modal
      title={<><i className="ti ti-currency-rupee" style={{ marginRight: 8 }} />{current ? t("Update CTC") : t("Assign CTC")} — {employee.full_name}</>}
      onClose={onClose}
      maxWidth={640}
      footer={
        <>
          <button className="btn btn-ghost" type="button" onClick={onClose}>{t("Cancel")}</button>
          <button className="btn btn-filled" type="button" onClick={submit} disabled={isSaving}>
            {isSaving ? <><i className="ti ti-loader-2 animate-spin" /> {t("Saving…")}</> : <><i className="ti ti-check" /> {savesSalary ? t("Save CTC") : t("Save changes")}</>}
          </button>
        </>
      }
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {error && <div className="alert alert-error" role="alert" style={{ marginBottom: 0 }}><i className="ti ti-alert-circle" /><span>{error}</span></div>}
        <div style={{ padding: "10px 14px", background: "var(--bg-low)", borderRadius: "var(--radius)", fontSize: 12, color: "var(--on-variant)" }}>
          <strong>{employee.employee_id}</strong> · {employee.department || "—"} · {employee.branch || "—"}
        </div>
        {current && (
          <div className="alert alert-info" style={{ marginBottom: 0 }}>
            <i className="ti ti-info-circle" />
            <span>{t("Current CTC:")} <strong>{formatRupees(current.annual_ctc)}{t("/year")}</strong> {t("(effective {date}). Saving a different amount adds a new record; changing only the date moves this record's start date.", { date: formatDate(current.effective_from) })}</span>
          </div>
        )}
        <div className="form-row cols-2">
          <div className="field-group">
            <label className="field-label" htmlFor="ctc-annual">{t("Annual CTC (₹) *")}</label>
            <input id="ctc-annual" type="number" className="field-input" min={0} step={1000} placeholder={t("e.g. 600000")} value={annualCtc} onChange={event => setField("annualCtc", event.target.value)} />
          </div>
          <div className="field-group">
            <label className="field-label" htmlFor="ctc-variable">{t("Annual Variable Pay (₹)")}</label>
            <input id="ctc-variable" type="number" className="field-input" min={0} step={1000} placeholder="0" value={variablePay} onChange={event => setField("variablePay", event.target.value)} />
            <span style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 4, display: "block" }}>{t("Part of the CTC; never spread into monthly pay.")}</span>
          </div>
          <div className="field-group">
            <label className="field-label">{t("Effective From *")}</label>
            <DateInput className="field-input" value={effectiveFrom} onChange={value => setField("effectiveFrom", value)} />
          </div>
        </div>
        <div className="field-group">
          <label className="field-label">{t("Salary Structure Override")}</label>
          <select className="field-input field-select" value={structure} onChange={event => setField("structure", event.target.value)}>
            <option value="">{t("— Use Company Code / company default —")}</option>
            {structures.filter(item => item.is_active).map(item => <option key={item.id} value={item.id}>{item.name}{item.is_default ? ` ${t("(Default)")}` : ""}</option>)}
          </select>
        </div>
        <CtcBreakdownPreview preview={ctcPreview.preview} loading={ctcPreview.loading} error={ctcPreview.error}
          visibleLineCodes={visibleLineCodes} />
        {canChangePayrollStatus && (
          <div className="field-group">
            <label className="field-label">{t("Status")}</label>
            <select className="field-input field-select" value={isPayrollActive ? "active" : "inactive"} onChange={event => setField("isPayrollActive", event.target.value === "active")}>
              <option value="active">{t("Active")}</option>
              <option value="inactive">{t("Inactive")}</option>
            </select>
            {!isPayrollActive && (
              <span style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 4, display: "block" }}>
                {t("{name} will not be calculated in payroll until made active again. A draft payslip is removed when the payroll is recomputed; approved or paid payroll does not change.", { name: employee.full_name })}
              </span>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}
