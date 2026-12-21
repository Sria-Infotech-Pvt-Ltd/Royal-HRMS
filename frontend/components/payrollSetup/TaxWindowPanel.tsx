"use client";

// When employees may declare, when proofs are accepted (its last day is the proof cut-off for the tax projection), and the date after
// which an employee can no longer change their tax regime. One row per financial year.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import DateInput from "@/components/shared/DateInput";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { TaxWindow } from "@/types/payrollSetup";
import styles from "./setup.module.css";

interface TaxWindowPanelProps { canEdit: boolean }

const EMPTY = { financial_year_start: String(new Date().getFullYear()), declaration_open_from: "", declaration_open_to: "", proof_open_from: "", proof_open_to: "", regime_lock_date: "" };

export default function TaxWindowPanel({ canEdit }: TaxWindowPanelProps) {
  const t = useT();
  const { rows, loading, refetch } = useSetupList<TaxWindow>(API.payroll.setup.taxWindows);
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState(EMPTY);
  const [problems, setProblems] = useState<string[]>([]);
  const date = (key: keyof typeof EMPTY, label: string) => (
    <label className="f" style={{ width: 170 }}>{label}
      <DateInput className="finput" style={{ height: 38 }} value={form[key]} onChange={iso => setForm({ ...form, [key]: iso })} ariaLabel={label} /></label>
  );

  async function save() {
    const body = { ...form, financial_year_start: Number(form.financial_year_start), regime_lock_date: form.regime_lock_date || null };
    const result = await send<TaxWindow>("post", API.payroll.setup.taxWindows, body);
    if (!result.ok) { setProblems(result.problems.length ? result.problems : [result.message]); return; }
    setProblems([]);
    refetch();
  }

  return (
    <div>
      {canEdit && (
        <div className={styles.toolbar} style={{ alignItems: "flex-end" }}>
          <label className="f" style={{ width: 110 }}>{t("Financial year starting")}
            <input className="finput" style={{ height: 38 }} inputMode="numeric" value={form.financial_year_start} aria-label={t("Financial year starting")} onChange={event => setForm({ ...form, financial_year_start: event.target.value })} /></label>
          {date("declaration_open_from", t("Declarations open from"))}
          {date("declaration_open_to", t("Declarations open to"))}
          {date("proof_open_from", t("Proofs open from"))}
          {date("proof_open_to", t("Proof cut-off"))}
          {date("regime_lock_date", t("Regime locked after"))}
          <button className="btn btn-filled" type="button" onClick={save} disabled={isSending || !form.declaration_open_from || !form.declaration_open_to || !form.proof_open_from || !form.proof_open_to}>{t("Save window")}</button>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      <div className={styles.wrap}>
        {loading ? <div className={styles.empty}>{t("Loading…")}</div> : rows.length === 0 ? <div className={styles.empty}>{t("No declaration windows yet.")}</div> : (
          <table className={styles.table}>
            <thead><tr><th>{t("Financial year")}</th><th>{t("Declarations")}</th><th>{t("Proofs")}</th><th>{t("Regime locked after")}</th></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.id}><td>{row.financial_year_start}</td><td>{formatDate(row.declaration_open_from)} → {formatDate(row.declaration_open_to)}</td>
                <td>{row.proof_open_from} → {row.proof_open_to}</td><td>{row.regime_lock_date ?? "—"}</td></tr>
            ))}</tbody>
          </table>
        )}
      </div>
    </div>
  );
}
