"use client";

// One salary structure: its name and frequency, its rows (StructureRowsEditor), the problems that block submitting it,
// and the actions. A draft can be changed, checked and submitted; a submitted one is locked and can be copied into the
// next version (a draft) or cancelled; nothing is ever deleted.

import { useState } from "react";
import Modal from "@/components/Modal";
import { useSetupList, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { orderRows } from "@/lib/payrollSetup";
import type { SalaryComponent, SalaryStructure, StructureRow } from "@/types/payrollSetup";
import StructureRowsEditor from "./StructureRowsEditor";
import styles from "./setup.module.css";

interface StructureEditorProps {
  structure: SalaryStructure;
  canEdit: boolean;
  onClose: () => void;
  onChanged: (structure?: SalaryStructure) => void;
}

export default function StructureEditor({ structure, canEdit, onClose, onChanged }: StructureEditorProps) {
  const t = useT();
  const { rows: components } = useSetupList<SalaryComponent>(API.payroll.setup.components);
  const { send, isSending } = useSetupSend();
  const typeOf = (code: string) => components.find(component => component.abbreviation === code)?.type;
  const [rows, setRows] = useState<StructureRow[]>(structure.rows);
  const [name, setName] = useState(structure.name);
  const [frequency, setFrequency] = useState(structure.payroll_frequency);
  const [problems, setProblems] = useState<string[] | null>(null);
  const [notice, setNotice] = useState("");
  const isLocked = !canEdit || structure.status !== "draft";
  const orderedRows = components.length ? orderRows(rows, typeOf) : rows;

  async function saveAll(): Promise<boolean> {
    const header = await send<SalaryStructure>("patch", API.payroll.setup.structure(structure.id), { name, payroll_frequency: frequency });
    if (!header.ok) { setNotice(header.message); return false; }
    const saved = await send<SalaryStructure & { problems: string[] }>("put", API.payroll.setup.structureRows(structure.id), {
      rows: orderedRows.map(row => ({ abbreviation: row.abbreviation, formula: row.formula, condition: row.condition, amount: row.amount, sequence: row.sequence })),
    });
    if (!saved.ok) { setProblems(saved.problems.length ? saved.problems : [saved.message]); return false; }
    setProblems(saved.data?.problems ?? []);
    setNotice(t("Saved."));
    onChanged();
    return true;
  }

  async function act(kind: "submit" | "cancel" | "copy") {
    if (kind === "submit" && !(await saveAll())) return;
    const url = kind === "submit" ? API.payroll.setup.structureSubmit(structure.id)
      : kind === "cancel" ? API.payroll.setup.structureCancel(structure.id) : API.payroll.setup.structureCopy(structure.id);
    const result = await send<SalaryStructure>("post", url);
    if (!result.ok) { setProblems(result.problems.length ? result.problems : [result.message]); return; }
    if (kind === "copy" && result.data) { onChanged(result.data); return; }   // the list opens the new draft version
    onChanged();
    onClose();
  }

  const footer = (
    <>
      {notice && <span style={{ fontSize: 12, color: "var(--muted)", marginRight: "auto" }}>{notice}</span>}
      <button className="btn btn-ghost" type="button" onClick={onClose} disabled={isSending}>{t("Close")}</button>
      {canEdit && structure.status === "published" && (
        <>
          <button className="btn btn-ghost" type="button" onClick={() => act("cancel")} disabled={isSending}>{t("Cancel structure")}</button>
          <button className="btn btn-filled" type="button" onClick={() => act("copy")} disabled={isSending}>{t("Copy as new version")}</button>
        </>
      )}
      {!isLocked && (
        <>
          <button className="btn btn-ghost" type="button" onClick={saveAll} disabled={isSending}>{t("Save draft")}</button>
          <button className="btn btn-filled" type="button" onClick={() => act("submit")} disabled={isSending}>{t("Submit")}</button>
        </>
      )}
    </>
  );

  return (
    <Modal title={<div className="text-[18px] font-bold">{structure.code} <span className="chip">{t("Version {n}", { n: structure.version })}</span> <span className="chip brand">{t(structure.status_label)}</span></div>}
      onClose={onClose} size="lg" maxWidth={1100} closeDisabled={isSending} footer={footer}>
      <div style={{ display: "grid", gap: 16 }}>
        {structure.status !== "draft" && (
          <div className="note info"><b>{t("This structure is locked")}</b>{t("A submitted structure never changes. Copy it to make the next version, change the copy, and submit that.")}</div>
        )}
        <div className="g2">
          <div className="f">
            <label htmlFor="structure-name">{t("Name")}</label>
            <input id="structure-name" className="finput" value={name} disabled={isLocked} onChange={event => setName(event.target.value)} />
          </div>
          <div className="f">
            <label htmlFor="structure-frequency">{t("Payroll frequency")}</label>
            <select id="structure-frequency" className="finput" value={frequency} disabled={isLocked} onChange={event => setFrequency(event.target.value as SalaryStructure["payroll_frequency"])}>
              <option value="monthly">{t("Monthly")}</option>
              <option value="fortnightly">{t("Fortnightly")}</option>
              <option value="biweekly">{t("Bi-weekly")}</option>
              <option value="weekly">{t("Weekly")}</option>
              <option value="daily">{t("Daily")}</option>
            </select>
            {frequency !== "monthly" && <span className="hint bad">{t("Only monthly payroll is switched on for now.")}</span>}
          </div>
        </div>
        {problems && (problems.length ? (
          <div className={styles.problems} role="alert"><b>{t("Fix these before submitting:")}</b><ul>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul></div>
        ) : <div className={styles.allGood} role="status"><i className="ti ti-circle-check" /> {t("No problems: this structure can be submitted.")}</div>)}
        <StructureRowsEditor rows={orderedRows} components={components} isLocked={isLocked} onChange={next => { setRows(next); setProblems(null); setNotice(""); }} />
      </div>
    </Modal>
  );
}
