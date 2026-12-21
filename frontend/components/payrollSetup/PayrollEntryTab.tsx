"use client";

// Payroll entry: pick a period (and optionally branch / department / designation), read the pre-run report, create the entry,
// start slip creation in the background and watch it, then submit (a different person from the preparer) or cancel.
// Everything here is SHADOW: it never reaches live payroll or payments.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import DateInput from "@/components/shared/DateInput";
import { useFetch } from "@/hooks/useFetch";
import { usePayrollEntryActions } from "@/hooks/usePayrollEntry";
import { useT } from "@/hooks/useI18n";
import { rowsOf } from "@/lib/listResponse";
import { API } from "@/lib/api/endpoints";
import type { EntryRequest, Paged, PayrollEntry, PreRunReport } from "@/types/payrollSetup";
import PayrollEntryDetail from "./PayrollEntryDetail";
import PreRunReportView from "./PreRunReportView";
import styles from "./setup.module.css";

const EMPTY_REQUEST: EntryRequest = { period_start: "", period_end: "", branch: "", department: "", designation: "" };
export const ENTRY_TONE: Record<PayrollEntry["status"], string> = { draft: "warn", creating: "info", slips_created: "warn", submitted: "ok", cancelled: "" };
const NARROW = { height: 38 } as const;

interface PayrollEntryTabProps { canEdit: boolean }

export default function PayrollEntryTab({ canEdit }: PayrollEntryTabProps) {
  const t = useT();
  const list = useFetch<Paged<PayrollEntry>>(`${API.payroll.setup.entries}?page_size=50`);
  const actions = usePayrollEntryActions();
  const [form, setForm] = useState<EntryRequest>(EMPTY_REQUEST);
  const [report, setReport] = useState<PreRunReport | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const entries = rowsOf<PayrollEntry>(list.data);
  const hasDates = form.period_start !== "" && form.period_end !== "";
  const set = (patch: Partial<EntryRequest>) => { setForm(current => ({ ...current, ...patch })); setReport(null); };
  const fail = (result: { problems: string[]; message: string }) => setProblems(result.problems.length ? result.problems : [result.message]);

  async function check() {
    const result = await actions.check(form);
    if (!result.ok || !result.data) { fail(result); return; }
    setProblems([]);
    setReport(result.data);
  }
  async function create() {
    const result = await actions.create(form);
    if (!result.ok || !result.data) { fail(result); return; }
    setProblems([]);
    setReport(null);
    setSelected(result.data.id);
    list.refetch();
  }

  return (
    <div>
      {canEdit && (
        <div className={styles.toolbar}>
          <DateInput className="finput" style={{ ...NARROW, width: 160 }} value={form.period_start} onChange={iso => set({ period_start: iso })} ariaLabel={t("Period start")} />
          <DateInput className="finput" style={{ ...NARROW, width: 160 }} value={form.period_end} onChange={iso => set({ period_end: iso })} ariaLabel={t("Period end")} />
          <input className="finput" style={{ ...NARROW, width: 140 }} value={form.branch} onChange={event => set({ branch: event.target.value })} placeholder={t("Branch")} aria-label={t("Branch")} />
          <input className="finput" style={{ ...NARROW, width: 140 }} value={form.department} onChange={event => set({ department: event.target.value })} placeholder={t("Department")} aria-label={t("Department")} />
          <input className="finput" style={{ ...NARROW, width: 140 }} value={form.designation} onChange={event => set({ designation: event.target.value })} placeholder={t("Designation")} aria-label={t("Designation")} />
          <button className="btn" type="button" onClick={check} disabled={actions.isSending || !hasDates}>{t("Run pre-run check")}</button>
          <button className="btn btn-filled" type="button" onClick={create} disabled={actions.isSending || !hasDates}>{t("Create entry")}</button>
        </div>
      )}
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      {report && <PreRunReportView report={report} />}
      <div className={styles.wrap}>
        {list.loading ? <div className={styles.empty}>{t("Loading…")}</div> : entries.length === 0 ? (
          <div className={styles.empty}>{t("No payroll entries yet.")}</div>
        ) : (
          <table className={styles.table}>
            <thead><tr><th>{t("Period")}</th><th>{t("Employees")}</th><th>{t("Slips created")}</th><th>{t("Failed")}</th><th>{t("Status")}</th></tr></thead>
            <tbody>
              {entries.map(row => (
                <tr key={row.id} className={styles.clickable} onClick={() => setSelected(row.id)}>
                  <td>{formatDate(row.period_start)} → {formatDate(row.period_end)}</td><td>{row.total_employees}</td><td>{row.created_count}</td><td>{row.failed_count}</td>
                  <td><span className={`chip ${ENTRY_TONE[row.status]}`}>{t(row.status_display)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {selected && <PayrollEntryDetail key={selected} entryId={selected} canEdit={canEdit} onChanged={list.refetch} />}
    </div>
  );
}
