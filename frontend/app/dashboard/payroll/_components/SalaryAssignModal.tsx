"use client";

// Assign / update one employee's annual CTC and whether payroll includes them (Status). Empty or non-positive CTC input is
// refused with a message (never silently), and the server says "no change" when the salary is already what is being saved.
// Changing only the Status saves just that, so someone with no salary can be marked inactive without entering a CTC.
// The date of joining is not changed here: it belongs to the employee record (Employee directory).

import { useState } from "react";
import Modal from "@/components/Modal";
import MasterDataHint, { type MasterListState } from "@/components/masterData/MasterDataHint";
import DateInput from "@/components/shared/DateInput";
import type { SalaryStructureListItem } from "@/types/payroll";
import type { SalaryEditChanges, SalarySetupRow, SalaryValues } from "@/types/salarySetup";
import { formatDate } from "@/lib/formatDate";
import { useT } from "@/hooks/useI18n";
import { useCtcPreview } from "@/hooks/useCtcPreview";
import { useVisiblePayLines } from "@/hooks/useVisiblePayLines";
import { useFetch } from "@/hooks/useFetch";
import { arrearsTotal, useSalaryImpact } from "@/hooks/useSalaryImpact";
import { API } from "@/lib/api/endpoints";
import SalaryHistoryList from "@/components/payroll/SalaryHistoryList";
import type { EmployeeSalaryConfig } from "@/types/payroll";
import CtcBreakdownPreview from "./CtcBreakdownPreview";
import SalaryImpactReview from "./SalaryImpactReview";

interface Props {
  employee: SalarySetupRow;
  structures: SalaryStructureListItem[];
  structureList: MasterListState;
  /** Shows the Status (payroll active / inactive) field; false when the viewer may not change it. */
  canChangePayrollStatus: boolean;
  /** Opens with the salary history shown first (the list's Salary history link). */
  opensHistory?: boolean;
  onClose: () => void;
  /** Throws a readable error to show in the dialog; resolves when the changes are saved. */
  onSave: (changes: SalaryEditChanges) => Promise<void>;
  /** A past salary was deleted from the history (with the server's message): what this dialog shows is out of date. */
  onHistoryDeleted?: (message: string) => void;
}

const formatRupees = (amount: number | string) => `₹${Number(amount).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;
const wholeRupees = (amount: string | undefined) => (amount ? String(Math.round(Number(amount))) : "");

interface Form {
  annualCtc: string; variablePay: string; effectiveFrom: string; structure: string; isPayrollActive: boolean;
  isHistorical: boolean; reason: string; reasonNote: string;
}

const REASONS = [
  { value: "increment", label: "Annual revision" },
  { value: "promotion", label: "Promotion" },
  { value: "market_correction", label: "Market correction" },
  { value: "correction", label: "Correction" },
  { value: "other", label: "Other" },
];

export default function SalaryAssignModal({ employee, structures, structureList, canChangePayrollStatus, opensHistory = false, onClose, onSave, onHistoryDeleted }: Props) {
  const t = useT();
  const current = employee.salary;
  const [form, setForm] = useState<Form>({
    annualCtc: wholeRupees(current?.annual_ctc),
    variablePay: Number(current?.annual_variable_pay ?? 0) > 0 ? wholeRupees(current?.annual_variable_pay) : "",
    effectiveFrom: current?.effective_from ?? new Date().toISOString().split("T")[0],
    structure: current?.salary_structure ?? "",
    isPayrollActive: employee.payroll_active,
    isHistorical: false, reason: "", reasonNote: "",
  });
  const [showsHistory, setShowsHistory] = useState(opensHistory);
  const history = useFetch<EmployeeSalaryConfig[]>(showsHistory ? API.payroll.employeeSalaryHistory(employee.uuid) : null);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { annualCtc, variablePay, effectiveFrom, structure, isPayrollActive, isHistorical, reason, reasonNote } = form;
  const setField = <K extends keyof Form>(key: K, value: Form[K]) => setForm(prev => ({ ...prev, [key]: value }));
  const ctcPreview = useCtcPreview({
    employeeId: employee.uuid, annualCtc, annualVariablePay: variablePay, effectiveFrom, structureId: structure,
  });
  const visibleLineCodes = useVisiblePayLines();

  const isStatusChanged = isPayrollActive !== employee.payroll_active;
  const isVariableEdited = (Number(variablePay || 0)) !== Math.round(Number(current?.annual_variable_pay ?? 0));
  // A historical correction is always a record of its own, even at the present pay.
  const isPayEdited = isHistorical || (current
    ? annualCtc !== wholeRupees(current.annual_ctc) || structure !== (current.salary_structure ?? "") || isVariableEdited
    : annualCtc.trim() !== "");
  // Same pay on a different date corrects the current record's date. (Sent as a new salary, the server would answer
  // "no change": the same pay dated differently is not a new revision, so the date used to be silently dropped.)
  const isOnlyDateEdited = !!current && !isPayEdited && effectiveFrom !== current.effective_from;
  const isSalaryEdited = isPayEdited || isOnlyDateEdited;
  // A dialog where nothing changed still asks the server, which answers "no change" as before.
  const savesSalary = isSalaryEdited || !isStatusChanged;

  const amount = Number(annualCtc);
  const variable = Number(variablePay || 0);
  const isAmountValid = annualCtc.trim() !== "" && Number.isFinite(amount) && amount > 0;
  const isVariableValid = Number.isFinite(variable) && variable >= 0 && variable <= amount;
  const values: SalaryValues | null = isPayEdited && isAmountValid && isVariableValid && effectiveFrom ? {
    annual_ctc: annualCtc, annual_variable_pay: String(variable), effective_from: effectiveFrom,
    salary_structure: structure || null, reason, reason_note: reasonNote.trim(), historical_correction: isHistorical,
  } : null;
  // The reason does not change the figures, so typing it does not ask for the review again.
  const review = useSalaryImpact(employee.uuid, values && { ...values, reason: "", reason_note: "" });

  // The present salary's own start date is never the date of an earlier one, so that date is asked for.
  function changeType(toHistorical: boolean) {
    const present = current?.effective_from ?? "";
    setForm(prev => ({
      ...prev, isHistorical: toHistorical, reason: toHistorical ? "correction" : "",
      effectiveFrom: toHistorical ? (prev.effectiveFrom === present ? "" : prev.effectiveFrom) : prev.effectiveFrom || present,
    }));
  }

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
    if (annualCtc.trim() === "") { setError(t("Enter the annual CTC.")); return; }
    if (!isAmountValid) { setError(t("Annual CTC must be a number greater than 0.")); return; }
    if (!isVariableValid) {
      setError(t("Annual variable pay must be between 0 and the annual CTC."));
      return;
    }
    if (isHistorical && !reasonNote.trim()) { setError(t("Say why this historical correction is made.")); return; }
    const { recompute, arrears, arrearsMonth } = review.choices;
    const isReviewed = !!review.impact;
    await saveChanges({
      ...unchangedSalary,
      salary: {
        ...(values ?? {
          annual_ctc: annualCtc, annual_variable_pay: String(variable), effective_from: effectiveFrom,
          salary_structure: structure || null, reason, reason_note: reasonNote.trim(), historical_correction: false,
        }),
        recompute_cycles: isReviewed ? recompute : [],
        arrears_cycles: isReviewed ? arrears : [],
        ...(review.impact && arrears.length > 0
          ? { arrears_month: arrearsMonth, expected_arrears_total: arrearsTotal(review.impact, arrears) } : {}),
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

  const historySection = current && (
    <div>
      <button type="button" className="btn btn-ghost btn-sm" aria-expanded={showsHistory} onClick={() => setShowsHistory(!showsHistory)}>
        <i className="ti ti-history" /> {showsHistory ? t("Hide salary history") : t("Show salary history")}
      </button>
      {showsHistory && history.loading && <p style={{ fontSize: 12 }}>{t("Loading…")}</p>}
      {showsHistory && history.error && <div className="alert alert-error" role="alert">{history.error}</div>}
      {showsHistory && history.data && <SalaryHistoryList dateSeparator="/" rows={history.data} onDeleted={onHistoryDeleted} />}
    </div>
  );

  return (
    <Modal
      title={<><i className="ti ti-currency-rupee" style={{ marginRight: 8 }} />{current ? t("Update CTC") : t("Assign CTC")} — {employee.full_name}</>}
      onClose={onClose}
      maxWidth={820}
      footer={
        <>
          <button className="btn btn-ghost" type="button" onClick={onClose}>{t("Cancel")}</button>
          <button className="btn btn-filled" type="button" onClick={submit} disabled={isSaving || review.loading}>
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
        {opensHistory && historySection}
        {current && (
          <div className="alert alert-info" style={{ marginBottom: 0 }}>
            <i className="ti ti-info-circle" />
            <span>{t("Current CTC:")} <strong>{formatRupees(current.annual_ctc)}{t("/year")}</strong> {t("(effective {date}). Saving a different amount adds a new record; changing only the date moves this record's start date.", { date: formatDate(current.effective_from, "/") })}</span>
          </div>
        )}
        {employee.upcoming_salary && (
          <div className="alert alert-info" style={{ marginBottom: 0 }}>
            <i className="ti ti-calendar" />
            <span>{t("A change to {amount} a year is already recorded from {date}.", { amount: formatRupees(employee.upcoming_salary.annual_ctc), date: formatDate(employee.upcoming_salary.effective_from, "/") })}</span>
          </div>
        )}
        {current && (
          <div className="field-group">
            <label className="field-label" htmlFor="ctc-change-type">{t("Type of change")}</label>
            <select id="ctc-change-type" className="field-input field-select" value={isHistorical ? "historical" : "revision"}
              onChange={event => changeType(event.target.value === "historical")}>
              <option value="revision">{t("Salary revision")}</option>
              <option value="historical">{t("Historical correction")}</option>
            </select>
            <span style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 4, display: "block" }}>
              {isHistorical
                ? t("Adds a salary for an earlier period. The list keeps showing today's salary; this one is under Salary history. Released payslips do not change.")
                : t("A new salary from the date below. The present salary stays in the history.")}
            </span>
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
            <DateInput className="field-input" separator="/" value={effectiveFrom} onChange={value => setField("effectiveFrom", value)} />
          </div>
        </div>
        <div className="field-group">
          <label className="field-label">{t("Salary Structure Override")}</label>
          <select className="field-input field-select" value={structure} onChange={event => setField("structure", event.target.value)}>
            <option value="">{t("— Use Company Code / company default —")}</option>
            {structures.filter(item => item.is_active).map(item => <option key={item.id} value={item.id}>{item.name}{item.is_default ? ` ${t("(Default)")}` : ""}</option>)}
          </select>
          <MasterDataHint kind="salaryStructure" count={structures.filter(item => item.is_active).length} list={structureList} />
        </div>
        {isPayEdited && (
          <div className="form-row cols-2">
            <div className="field-group">
              <label className="field-label" htmlFor="ctc-reason">{t("Reason for change")}</label>
              <select id="ctc-reason" className="field-input field-select" value={reason} onChange={event => setField("reason", event.target.value)}>
                <option value="">{t("Not given")}</option>
                {REASONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
              </select>
            </div>
            <div className="field-group">
              <label className="field-label" htmlFor="ctc-reason-note">{isHistorical ? t("Note *") : t("Note")}</label>
              <input id="ctc-reason-note" className="field-input" maxLength={200} value={reasonNote} onChange={event => setField("reasonNote", event.target.value)} />
            </div>
          </div>
        )}
        {review.loading && <p style={{ fontSize: 12, color: "var(--on-variant)" }} role="status"><i className="ti ti-loader-2 animate-spin" aria-hidden /> {t("Checking the salary history and payroll…")}</p>}
        {review.error && (
          <div className="alert alert-warn" role="alert" style={{ marginBottom: 0 }}>
            <i className="ti ti-alert-triangle" />
            <span>
              {review.error}
              {review.needsHistorical && current && (
                <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 8 }}
                  onClick={() => setForm(prev => ({ ...prev, isHistorical: true, reason: "correction" }))}>
                  {t("Make this a historical correction")}
                </button>
              )}
            </span>
          </div>
        )}
        {review.impact && !review.impact.unchanged && (
          <SalaryImpactReview impact={review.impact} choices={review.choices} onChange={review.setChoices} />
        )}
        <CtcBreakdownPreview preview={ctcPreview.preview} loading={ctcPreview.loading} error={ctcPreview.error}
          visibleLineCodes={visibleLineCodes} />
        {!opensHistory && historySection}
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
