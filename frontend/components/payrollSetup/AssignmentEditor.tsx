"use client";

// Create a salary structure assignment (as a draft) or act on an existing one: submit a draft, cancel a submitted one.
// A salary change is a NEW assignment from a later date; the earlier ones stay as history.

import { useMemo, useState } from "react";
import { formatDate } from "@/lib/formatDate";
import DateInput from "@/components/shared/DateInput";
import Modal from "@/components/Modal";
import SearchableSelect from "@/components/SearchableSelect";
import FieldError from "@/components/shared/FieldError";
import { useFetch } from "@/hooks/useFetch";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { rowsOf } from "@/lib/listResponse";
import type { SalaryStructure, StructureAssignment, TaxSlab } from "@/types/payrollSetup";

interface EmployeeOption { uuid: string; employee_id: string; full_name: string }
interface AssignmentEditorProps { assignment: StructureAssignment | null; canEdit: boolean; onClose: () => void; onSaved: () => void }

export default function AssignmentEditor({ assignment, canEdit, onClose, onSaved }: AssignmentEditorProps) {
  const t = useT();
  const { send, isSending } = useSetupSend();
  const { data: employeePage } = useFetch<{ results: EmployeeOption[] }>(assignment ? null : `${API.payroll.setup.employeeOptions}?page_size=100`);
  const { rows: structures } = useSetupList<SalaryStructure>(API.payroll.setup.structures, { status: "published" });
  const { rows: slabs } = useSetupList<TaxSlab>(API.payroll.setup.taxSlabs);
  const [form, setForm] = useState({ employee: "", pay_structure: "", from_date: "", base: "", variable: "0", income_tax_slab: "", payroll_payable_account: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const employees = useMemo(() => rowsOf<EmployeeOption>(employeePage).map(person => ({ value: person.uuid, label: `${person.full_name} (${person.employee_id})` })), [employeePage]);
  const set = (patch: Partial<typeof form>) => setForm(previous => ({ ...previous, ...patch }));

  async function create() {
    const body = { ...form, income_tax_slab: form.income_tax_slab || null };
    const result = await send<StructureAssignment>("post", API.payroll.setup.assignments, body);
    if (result.ok) { onSaved(); onClose(); return; }
    setErrors(result.fieldErrors);
    setMessage(result.message);
  }

  async function act(kind: "submit" | "cancel") {
    if (!assignment) return;
    const url = kind === "submit" ? API.payroll.setup.assignmentSubmit(assignment.id) : API.payroll.setup.assignmentCancel(assignment.id);
    const result = await send<StructureAssignment>("post", url);
    if (result.ok) { onSaved(); onClose(); return; }
    setMessage(result.problems.join(" ") || result.message);
  }

  const footer = (
    <>
      <button className="btn btn-ghost" type="button" onClick={onClose} disabled={isSending}>{t("Close")}</button>
      {canEdit && !assignment && <button className="btn btn-filled" type="button" onClick={create} disabled={isSending}>{t("Save as draft")}</button>}
      {canEdit && assignment?.status === "draft" && <button className="btn btn-filled" type="button" onClick={() => act("submit")} disabled={isSending}>{t("Submit")}</button>}
      {canEdit && assignment?.status === "submitted" && <button className="btn btn-ghost" type="button" onClick={() => act("cancel")} disabled={isSending}>{t("Cancel assignment")}</button>}
    </>
  );

  return (
    <Modal title={<div className="text-[18px] font-bold">{assignment ? t("Salary structure assignment") : t("New assignment")}</div>}
      onClose={onClose} maxWidth={640} closeDisabled={isSending} footer={footer}>
      <div style={{ display: "grid", gap: 14 }}>
        {message && <div className="alert alert-error" role="alert">{message}</div>}
        {assignment ? (
          <div className="kvlist" style={{ fontSize: 13 }}>
            <div><b>{t("Employee")}:</b> {assignment.employee_name} ({assignment.employee_code})</div>
            <div><b>{t("Structure")}:</b> {assignment.structure_code ?? "—"}</div>
            <div><b>{t("From date")}:</b> {formatDate(assignment.from_date)}</div>
            <div><b>{t("Base")}:</b> {assignment.base} · <b>{t("Variable")}:</b> {assignment.variable}</div>
            <div><b>{t("Status")}:</b> {t(assignment.status_label)}</div>
          </div>
        ) : (
          <>
            <div className="f">
              <label>{t("Employee")} <span className="req">*</span></label>
              <SearchableSelect value={form.employee} onChange={employee => set({ employee })} options={employees} inputClassName="finput" placeholder={t("Select an employee")} />
              <FieldError message={errors.employee} />
            </div>
            <div className="g2">
              <div className="f">
                <label htmlFor="assignment-structure">{t("Salary structure")} <span className="req">*</span></label>
                <select id="assignment-structure" className="finput" value={form.pay_structure} onChange={event => set({ pay_structure: event.target.value })}>
                  <option value="">{t("Select a submitted structure")}</option>
                  {structures.map(structure => <option key={structure.id} value={structure.id}>{structure.code} · {structure.name}</option>)}
                </select>
                <FieldError message={errors.pay_structure} />
              </div>
              <div className="f">
                <label htmlFor="assignment-from">{t("From date")} <span className="req">*</span></label>
                <DateInput id="assignment-from" className="finput" value={form.from_date} onChange={iso => set({ from_date: iso })} />
                <FieldError message={errors.from_date} />
              </div>
              <div className="f">
                <label htmlFor="assignment-base">{t("Base (per month)")} <span className="req">*</span></label>
                <input id="assignment-base" className="finput" inputMode="decimal" value={form.base} onChange={event => set({ base: event.target.value })} />
                <FieldError message={errors.base} />
              </div>
              <div className="f">
                <label htmlFor="assignment-variable">{t("Variable (per month)")}</label>
                <input id="assignment-variable" className="finput" inputMode="decimal" value={form.variable} onChange={event => set({ variable: event.target.value })} />
              </div>
              <div className="f">
                <label htmlFor="assignment-slab">{t("Income tax slab")}</label>
                <select id="assignment-slab" className="finput" value={form.income_tax_slab} onChange={event => set({ income_tax_slab: event.target.value })}>
                  <option value="">{t("From the employee's tax declaration")}</option>
                  {slabs.map(slab => <option key={slab.id} value={slab.id}>{slab.name || `${slab.regime.toUpperCase()} ${slab.financial_year_start}`}</option>)}
                </select>
              </div>
              <div className="f">
                <label htmlFor="assignment-account">{t("Payroll payable account")}</label>
                <input id="assignment-account" className="finput" value={form.payroll_payable_account} onChange={event => set({ payroll_payable_account: event.target.value })} />
              </div>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
