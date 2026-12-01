"use client";

// The rebate and surcharge part of an income tax slab. Every figure is data entered here (nothing is built into the code): the
// demo values are fictional and must be verified with a chartered accountant before any real use.

import { useT } from "@/hooks/useI18n";
import type { SurchargeRow } from "@/types/payrollSetup";
import styles from "./setup.module.css";

export interface RebateForm {
  rebate_threshold: string;
  rebate_max: string;
  rebate_marginal_relief: boolean;
  surcharge_marginal_relief: boolean;
}

interface TaxRebateSurchargeProps {
  form: RebateForm;
  surcharge: SurchargeRow[];
  canEdit: boolean;
  onForm: (patch: Partial<RebateForm>) => void;
  onSurcharge: (rows: SurchargeRow[]) => void;
}

export default function TaxRebateSurcharge({ form, surcharge, canEdit, onForm, onSurcharge }: TaxRebateSurchargeProps) {
  const t = useT();
  const update = (index: number, patch: Partial<SurchargeRow>) => onSurcharge(surcharge.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  return (
    <>
      <div className="sechead">{t("REBATE")}</div>
      <div className="g2">
        <div className="f"><label htmlFor="slab-rebate-threshold">{t("Rebate applies up to taxable income of")}</label>
          <input id="slab-rebate-threshold" className="finput" inputMode="decimal" value={form.rebate_threshold} disabled={!canEdit} onChange={event => onForm({ rebate_threshold: event.target.value })} /></div>
        <div className="f"><label htmlFor="slab-rebate-max">{t("Largest rebate (blank = all the tax)")}</label>
          <input id="slab-rebate-max" className="finput" inputMode="decimal" value={form.rebate_max} disabled={!canEdit} onChange={event => onForm({ rebate_max: event.target.value })} /></div>
      </div>
      <label className="chkline"><input type="checkbox" checked={form.rebate_marginal_relief} disabled={!canEdit} onChange={event => onForm({ rebate_marginal_relief: event.target.checked })} />{t("Marginal relief just above the rebate limit")}</label>
      <div className="sechead">{t("SURCHARGE BANDS")}</div>
      {surcharge.map((row, index) => (
        <div key={index} className="g2">
          <input className="finput" inputMode="decimal" value={row.from_amount} disabled={!canEdit} aria-label={t("Surcharge from income")} onChange={event => update(index, { from_amount: event.target.value })} />
          <span style={{ display: "flex", gap: 6 }}>
            <input className="finput" inputMode="decimal" value={row.percent} disabled={!canEdit} aria-label={t("Surcharge percent")} onChange={event => update(index, { percent: event.target.value })} />
            {canEdit && <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Remove surcharge band")} onClick={() => onSurcharge(surcharge.filter((_, at) => at !== index))}><i className="ti ti-trash" /></button>}
          </span>
        </div>
      ))}
      {canEdit && <button type="button" className="add" onClick={() => onSurcharge([...surcharge, { from_amount: "", percent: "" }])}>{t("+ Add surcharge band")}</button>}
      <label className="chkline"><input type="checkbox" checked={form.surcharge_marginal_relief} disabled={!canEdit} onChange={event => onForm({ surcharge_marginal_relief: event.target.checked })} />{t("Marginal relief on the surcharge")}</label>
      <div className={styles.muted}>{t("Verify every rate and limit with a chartered accountant before use.")}</div>
    </>
  );
}
