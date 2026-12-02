"use client";

// Bank transfer file for a submitted entry (shadow: nothing is sent to a bank). Templates are data; the preview masks account numbers; making
// the file and downloading it need payroll.approve and are audit-logged. The file is not kept: download it when it is made.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useSetupDownload, useSetupSend } from "@/hooks/usePayrollSetup";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { rowsOf } from "@/lib/listResponse";
import { API } from "@/lib/api/endpoints";
import type { BankFileRecord, BankPreview, BankTemplate } from "@/types/payrollAccounting";
import type { Paged } from "@/types/payrollSetup";
import BankTemplateEditor from "./BankTemplateEditor";
import SubmittedEntryPicker from "./SubmittedEntryPicker";
import styles from "./setup.module.css";

interface BankFileTabProps { canEdit: boolean }

export default function BankFileTab({ canEdit }: BankFileTabProps) {
  const t = useT();
  const canApprove = usePermission("payroll.approve");
  const templates = useFetch<Paged<BankTemplate> & { sources?: string[] }>(`${API.payroll.setup.bankTemplates}?page_size=100`);
  const list = rowsOf<BankTemplate>(templates.data);
  const sources = (templates.data as { sources?: string[] } | null)?.sources ?? [];
  const [entryId, setEntryId] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [editing, setEditing] = useState<BankTemplate | "new" | null>(null);
  const preview = useFetch<BankPreview>(entryId && templateId ? `${API.payroll.setup.bankPreview(entryId)}?template=${templateId}` : null);
  const files = useFetch<Paged<BankFileRecord>>(entryId ? `${API.payroll.setup.bankFiles(entryId)}?page_size=100` : null);
  const fileRows = rowsOf<BankFileRecord>(files.data);
  const { send, isSending } = useSetupSend();
  const { download } = useSetupDownload();
  const [reason, setReason] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [message, setMessage] = useState("");

  async function make() {
    const result = await send<BankFileRecord>("post", API.payroll.setup.bankFiles(entryId), { template: templateId, reason });
    setProblems(result.ok ? [] : result.problems.length ? result.problems : [result.message]);
    if (result.ok && result.data) {
      setMessage(await download(API.payroll.setup.bankFileDownload(result.data.id), result.data.file_name) || `${t("File made and downloaded")}: ${result.data.file_name}`);
      setReason("");
      files.refetch();
    }
  }

  return (
    <div>
      <div className={styles.toolbar}>
        <select className="finput" style={{ width: 260, height: 38 }} value={templateId} onChange={event => setTemplateId(event.target.value)} aria-label={t("Bank file template")}>
          <option value="">{t("Choose a template")}</option>
          {list.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
        </select>
        <SubmittedEntryPicker value={entryId} onChange={setEntryId} />
        <span className={styles.grow} />
        {canEdit && <button className="btn" type="button" onClick={() => setEditing("new")}>{t("New template")}</button>}
        {canEdit && templateId && <button className="btn" type="button" onClick={() => setEditing(list.find(item => item.id === templateId) ?? null)}>{t("Edit template")}</button>}
      </div>
      {problems.length > 0 && <div className={styles.problems} role="alert" style={{ marginBottom: 12 }}><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>}
      {message && <p className="hint" role="status">{message}</p>}
      {preview.data && (
        <section aria-label={t("Bank file preview")}>
          <div className="sechead">{t("PREVIEW (ACCOUNT NUMBERS MASKED)")}</div>
          <p className="hint">{preview.data.count} {t("people")} · {t("total")} {preview.data.total} · {t("left out")}: {preview.data.excluded.withheld} {t("withheld")}, {preview.data.excluded.no_net_pay} {t("no net pay")}, {preview.data.excluded.no_bank_details} {t("no bank details")}</p>
          <div className={styles.wrap}>
            <table className={styles.table}>
              <thead><tr><th>#</th><th>{t("Employee code")}</th><th>{t("Account")}</th><th>IFSC</th><th>{t("Amount")}</th></tr></thead>
              <tbody>{preview.data.rows.map(row => <tr key={row.serial}><td>{row.serial}</td><td className={styles.mono}>{row.employee_code}</td><td className={styles.mono}>{row.account}</td><td className={styles.mono}>{row.ifsc}</td><td>{row.amount}</td></tr>)}</tbody>
            </table>
          </div>
          {canApprove && (
            <div className={styles.toolbar} style={{ marginTop: 10 }}>
              {fileRows.length > 0 ? (
                <input className="finput" style={{ width: 300, height: 38 }} value={reason} onChange={event => setReason(event.target.value)} placeholder={t("Reason for another version")} aria-label={t("Reason for another version")} maxLength={300} />
              ) : null}
              <button className="btn btn-filled" type="button" disabled={isSending} onClick={make}><i className="ti ti-download" /> {t("Make and download the file")}</button>
            </div>
          )}
        </section>
      )}
      {fileRows.length > 0 && (
        <section aria-label={t("Files made")} style={{ marginTop: 14 }}>
          <div className="sechead">{t("FILES MADE")}</div>
          <table className={styles.table}>
            <thead><tr><th>{t("Version")}</th><th>{t("File")}</th><th>{t("People")}</th><th>{t("Total")}</th><th>{t("Made by")}</th><th /></tr></thead>
            <tbody>{fileRows.map(row => (
              <tr key={row.id}><td>{row.version}</td><td>{row.file_name}</td><td>{row.row_count}</td><td>{row.total_amount}</td><td>{row.generated_by_name}</td>
                <td>{canApprove && <button className="btn btn-ghost btn-sm" type="button" onClick={async () => setMessage(await download(API.payroll.setup.bankFileDownload(row.id), row.file_name))}>{t("Download again")}</button>}</td></tr>
            ))}</tbody>
          </table>
        </section>
      )}
      {editing && <BankTemplateEditor template={editing === "new" ? null : editing} sources={sources} canEdit={canEdit} onClose={() => setEditing(null)} onSaved={templates.refetch} />}
    </div>
  );
}
