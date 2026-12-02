"use client";

// A bank's file layout as data: column order and headers (each fed from a fixed list of fields), date format, file type and file name.

import { useState } from "react";
import Modal from "@/components/Modal";
import { useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { BankColumn, BankTemplate } from "@/types/payrollAccounting";
import styles from "./setup.module.css";

interface BankTemplateEditorProps { template: BankTemplate | null; sources: string[]; canEdit: boolean; onClose: () => void; onSaved: () => void }

export default function BankTemplateEditor({ template, sources, canEdit, onClose, onSaved }: BankTemplateEditorProps) {
  const t = useT();
  const { send, isSending } = useSetupSend();
  const [form, setForm] = useState({
    code: template?.code ?? "", name: template?.name ?? "", date_format: template?.date_format ?? "%d-%m-%Y", file_type: template?.file_type ?? "csv",
    include_header: template?.include_header ?? true, file_name_pattern: template?.file_name_pattern ?? "salary_{period}_{version}.csv",
  });
  const [columns, setColumns] = useState<BankColumn[]>(template?.columns ?? [{ header: "", source: "account_number" }]);
  const [message, setMessage] = useState("");
  const update = (index: number, patch: Partial<BankColumn>) => setColumns(columns.map((column, at) => (at === index ? { ...column, ...patch } : column)));

  async function save() {
    const body = { ...form, columns };
    const result = template ? await send<BankTemplate>("patch", API.payroll.setup.bankTemplate(template.id), body) : await send<BankTemplate>("post", API.payroll.setup.bankTemplates, body);
    if (result.ok) { onSaved(); onClose(); return; }
    setMessage(result.message);
  }

  return (
    <Modal title={<div className="text-[18px] font-bold">{template ? t("Bank file template") : t("New bank file template")}</div>} onClose={onClose} maxWidth={760} closeDisabled={isSending}
      footer={<>
        <button className="btn btn-ghost" type="button" onClick={onClose} disabled={isSending}>{t("Close")}</button>
        {canEdit && <button className="btn btn-filled" type="button" onClick={save} disabled={isSending}>{isSending ? t("Saving…") : t("Save")}</button>}
      </>}>
      <div style={{ display: "grid", gap: 14 }}>
        {message && <div className="alert alert-error" role="alert">{message}</div>}
        <div className="g2">
          <div className="f"><label htmlFor="bank-code">{t("Code")}</label>
            <input id="bank-code" className="finput" value={form.code} disabled={!canEdit || Boolean(template)} onChange={event => setForm({ ...form, code: event.target.value.toUpperCase() })} /></div>
          <div className="f"><label htmlFor="bank-name">{t("Name")}</label>
            <input id="bank-name" className="finput" value={form.name} disabled={!canEdit} onChange={event => setForm({ ...form, name: event.target.value })} /></div>
          <div className="f"><label htmlFor="bank-type">{t("File type")}</label>
            <select id="bank-type" className="finput" value={form.file_type} disabled={!canEdit} onChange={event => setForm({ ...form, file_type: event.target.value as BankTemplate["file_type"] })}>
              <option value="csv">{t("CSV (comma)")}</option><option value="txt">{t("Text (pipe)")}</option></select></div>
          <div className="f"><label htmlFor="bank-date">{t("Date format")}</label>
            <input id="bank-date" className="finput" value={form.date_format} disabled={!canEdit} onChange={event => setForm({ ...form, date_format: event.target.value })} />
            <span className="hint">{t("For example %d-%m-%Y or %Y%m%d.")}</span></div>
          <div className="f"><label htmlFor="bank-file-name">{t("File name")}</label>
            <input id="bank-file-name" className="finput" value={form.file_name_pattern} disabled={!canEdit} onChange={event => setForm({ ...form, file_name_pattern: event.target.value })} />
            <span className="hint">{t("You can use {period}, {version} and {code}.")}</span></div>
        </div>
        <label className="chkline"><input type="checkbox" checked={form.include_header} disabled={!canEdit} onChange={event => setForm({ ...form, include_header: event.target.checked })} />{t("First line holds the column headers")}</label>
        <div className="sechead">{t("COLUMNS, IN ORDER")}</div>
        {columns.map((column, index) => (
          <div key={index} className="g2">
            <input className="finput" value={column.header} disabled={!canEdit} placeholder={t("Header")} aria-label={t("Column header")} maxLength={60} onChange={event => update(index, { header: event.target.value })} />
            <span style={{ display: "flex", gap: 6 }}>
              <select className="finput" value={column.source} disabled={!canEdit} aria-label={t("Column source")} onChange={event => update(index, { source: event.target.value })}>
                {sources.map(source => <option key={source} value={source}>{source}</option>)}
              </select>
              {canEdit && columns.length > 1 && <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Remove column")} onClick={() => setColumns(columns.filter((_, at) => at !== index))}><i className="ti ti-trash" /></button>}
            </span>
          </div>
        ))}
        {canEdit && <button type="button" className="add" onClick={() => setColumns([...columns, { header: "", source: sources[0] ?? "serial" }])}>{t("+ Add column")}</button>}
        <p className={styles.muted}>{t("The account number appears only inside the generated file, never on screen or in logs.")}</p>
      </div>
    </Modal>
  );
}
