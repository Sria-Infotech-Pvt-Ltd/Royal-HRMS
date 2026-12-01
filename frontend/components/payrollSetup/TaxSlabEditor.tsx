"use client";

// One income tax slab: regime and financial year, standard exemption, the slab rows (from, to, percent, optional
// condition) and charges on the tax such as cess. Rows must start at 0 and follow on without gaps; the server checks
// that too and explains what to fix.

import { useState } from "react";
import Modal from "@/components/Modal";
import { useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { SlabRow, SurchargeRow, TaxCharge, TaxSlab } from "@/types/payrollSetup";
import TaxRebateSurcharge, { type RebateForm } from "./TaxRebateSurcharge";
import styles from "./setup.module.css";

interface TaxSlabEditorProps { slab: TaxSlab | null; canEdit: boolean; onClose: () => void; onSaved: () => void }

const EMPTY_ROW: SlabRow = { from_amount: "", to_amount: null, percent: "", condition: "" };

export default function TaxSlabEditor({ slab, canEdit, onClose, onSaved }: TaxSlabEditorProps) {
  const t = useT();
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState({
    name: slab?.name ?? "", regime: slab?.regime ?? "new", financial_year_start: String(slab?.financial_year_start ?? new Date().getFullYear()),
    standard_exemption_amount: slab?.standard_exemption_amount ?? "0", allow_tax_exemption: slab?.allow_tax_exemption ?? true,
  });
  const [rebate, setRebate] = useState<RebateForm>({
    rebate_threshold: slab?.rebate_threshold ?? "0", rebate_max: slab?.rebate_max ?? "", rebate_marginal_relief: slab?.rebate_marginal_relief ?? true,
    surcharge_marginal_relief: slab?.surcharge_marginal_relief ?? true,
  });
  const [surcharge, setSurcharge] = useState<SurchargeRow[]>(slab?.surcharge ?? []);
  const [rows, setRows] = useState<SlabRow[]>(slab?.slabs.length ? slab.slabs : [{ ...EMPTY_ROW, from_amount: "0" }]);
  const [charges, setCharges] = useState<TaxCharge[]>(slab?.other_charges ?? [{ name: "Health and education cess", percent_of_tax: "4" }]);
  const [message, setMessage] = useState("");
  const updateRow = (index: number, patch: Partial<SlabRow>) => setRows(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)));

  async function save() {
    const body = { ...form, ...rebate, rebate_max: rebate.rebate_max || null, surcharge_rows: surcharge, financial_year_start: Number(form.financial_year_start), slab_rows: rows.map(row => ({ ...row, to_amount: row.to_amount || null })), other_charges: charges };
    const result = slab ? await send<TaxSlab>("patch", API.payroll.setup.taxSlab(slab.id), body) : await send<TaxSlab>("post", API.payroll.setup.taxSlabs, body);
    if (result.ok) { onSaved(); onClose(); return; }
    setMessage(result.message);
  }

  return (
    <Modal title={<div className="text-[18px] font-bold">{slab ? t("Income tax slab") : t("New income tax slab")}</div>} onClose={onClose} maxWidth={820} closeDisabled={isSending}
      footer={<>
        <button className="btn btn-ghost" type="button" onClick={onClose} disabled={isSending}>{t("Close")}</button>
        {canEdit && <button className="btn btn-filled" type="button" onClick={save} disabled={isSending}>{isSending ? t("Saving…") : t("Save")}</button>}
      </>}>
      <div style={{ display: "grid", gap: 14 }}>
        {message && <div className="alert alert-error" role="alert">{message}</div>}
        <div className="g3">
          <div className="f"><label htmlFor="slab-name">{t("Name")}</label>
            <input id="slab-name" className="finput" value={form.name} disabled={!canEdit} onChange={event => setForm({ ...form, name: event.target.value })} /></div>
          <div className="f"><label htmlFor="slab-regime">{t("Regime")}</label>
            <select id="slab-regime" className="finput" value={form.regime} disabled={!canEdit} onChange={event => setForm({ ...form, regime: event.target.value as TaxSlab["regime"] })}>
              <option value="new">{t("New regime")}</option><option value="old">{t("Old regime")}</option>
            </select></div>
          <div className="f"><label htmlFor="slab-year">{t("Financial year starting")}</label>
            <input id="slab-year" className="finput" inputMode="numeric" value={form.financial_year_start} disabled={!canEdit} onChange={event => setForm({ ...form, financial_year_start: event.target.value })} /></div>
          <div className="f"><label htmlFor="slab-exemption">{t("Standard exemption")}</label>
            <input id="slab-exemption" className="finput" inputMode="decimal" value={form.standard_exemption_amount} disabled={!canEdit} onChange={event => setForm({ ...form, standard_exemption_amount: event.target.value })} /></div>
        </div>
        <label className="chkline"><input type="checkbox" checked={form.allow_tax_exemption} disabled={!canEdit} onChange={event => setForm({ ...form, allow_tax_exemption: event.target.checked })} />{t("Approved tax declarations reduce taxable income")}</label>
        <div className="sechead">{t("SLABS (ANNUAL TAXABLE INCOME)")}</div>
        <table className={styles.table}>
          <thead><tr><th>{t("From")}</th><th>{t("To (blank = no limit)")}</th><th>{t("Tax %")}</th><th>{t("Condition (optional)")}</th><th /></tr></thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td><input className="finput" inputMode="decimal" value={row.from_amount} disabled={!canEdit} aria-label={t("From")} onChange={event => updateRow(index, { from_amount: event.target.value })} /></td>
                <td><input className="finput" inputMode="decimal" value={row.to_amount ?? ""} disabled={!canEdit} aria-label={t("To")} onChange={event => updateRow(index, { to_amount: event.target.value || null })} /></td>
                <td><input className="finput" inputMode="decimal" value={row.percent} disabled={!canEdit} aria-label={t("Tax %")} onChange={event => updateRow(index, { percent: event.target.value })} /></td>
                <td><input className={`finput ${styles.mono}`} value={row.condition} disabled={!canEdit} aria-label={t("Condition")} onChange={event => updateRow(index, { condition: event.target.value })} /></td>
                <td>{canEdit && rows.length > 1 && <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Remove row")} onClick={() => setRows(rows.filter((_, at) => at !== index))}><i className="ti ti-trash" /></button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {canEdit && <button type="button" className="add" onClick={() => setRows([...rows, { ...EMPTY_ROW, from_amount: rows[rows.length - 1]?.to_amount ?? "" }])}>{t("+ Add slab row")}</button>}
        <TaxRebateSurcharge form={rebate} surcharge={surcharge} canEdit={canEdit} onForm={patch => setRebate({ ...rebate, ...patch })} onSurcharge={setSurcharge} />
        <div className="sechead">{t("CHARGES ON THE TAX")}</div>
        {charges.map((charge, index) => (
          <div key={index} className="g2">
            <input className="finput" value={charge.name} disabled={!canEdit} aria-label={t("Charge name")} onChange={event => setCharges(charges.map((c, at) => (at === index ? { ...c, name: event.target.value } : c)))} />
            <input className="finput" inputMode="decimal" value={charge.percent_of_tax} disabled={!canEdit} aria-label={t("Percent of tax")} onChange={event => setCharges(charges.map((c, at) => (at === index ? { ...c, percent_of_tax: event.target.value } : c)))} />
          </div>
        ))}
      </div>
    </Modal>
  );
}
