"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useEmployeeLetters } from "@/hooks/useEmployeeLetters";
import type { IssueOutcome } from "@/types/letter";

interface Props {
  employeeId: string;
  employeeName: string;
  employeeEmail: string;
  onClose: () => void;
}

/** Issue a PDF letter to an employee: pick it, preview it with their details, issue it (and email it), and open letters issued before. */
export default function IssueLetterModal({ employeeId, employeeName, employeeEmail, onClose }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const letters = useEmployeeLetters(employeeId);
  const [code, setCode] = useState("");
  const [lastWorkingDate, setLastWorkingDate] = useState("");
  const [sendEmail, setSendEmail] = useState(true);
  const [isBusy, setBusy] = useState(false);

  const chosen = code || letters.payload?.available[0]?.code || "";
  const report = (outcome: IssueOutcome, done = "") => showToast(outcome.isOk ? outcome.message || done : outcome.message, outcome.isOk ? "success" : "error");

  async function run(action: () => Promise<IssueOutcome>, done = "") {
    setBusy(true);
    try { report(await action(), done); } finally { setBusy(false); }
  }

  const footer = (
    <>
      <button className="btn btn-ghost" onClick={onClose}>{t("Close")}</button>
      <button className="btn btn-ghost" disabled={!chosen || isBusy} onClick={() => run(() => letters.preview(chosen, lastWorkingDate))}>
        <i className="ti ti-eye" /> {t("Preview PDF")}
      </button>
      <button className="btn btn-filled" disabled={!chosen || isBusy} onClick={() => run(() => letters.issue(chosen, lastWorkingDate, sendEmail), t("Letter issued."))}>
        <i className="ti ti-send" /> {isBusy ? t("Working…") : t("Issue letter")}
      </button>
    </>
  );

  return (
    <Modal title={`${t("Issue a letter")} · ${employeeName}`} onClose={onClose} footer={footer} closeDisabled={isBusy} scrollBody>
      {letters.isLoading && <div>{t("Loading…")}</div>}
      {letters.error && <div role="alert" style={{ color: "var(--error)" }}>{letters.error}</div>}
      {letters.payload && letters.payload.available.length === 0 && <div>{t("No letters are available to you. Ask an administrator to switch one on under Settings → Letters (PDF).")}</div>}
      {letters.payload && letters.payload.available.length > 0 && (
        <div style={{ display: "grid", gap: 12 }}>
          <label>
            <div className="field-label">{t("Letter")}</div>
            <select className="field-input" value={chosen} onChange={event => setCode(event.target.value)} style={{ width: "100%" }}>
              {letters.payload.available.map(letter => <option key={letter.code} value={letter.code}>{letter.name}</option>)}
            </select>
          </label>
          <label>
            <div className="field-label">{t("Last working date (for relieving and experience letters)")}</div>
            <input className="field-input" type="date" value={lastWorkingDate} onChange={event => setLastWorkingDate(event.target.value)} />
          </label>
          <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}>
            <input type="checkbox" checked={sendEmail} disabled={!employeeEmail} onChange={event => setSendEmail(event.target.checked)} />
            {employeeEmail ? `${t("Also email it to")} ${employeeEmail}` : t("This employee has no email address.")}
          </label>
        </div>
      )}
      {letters.payload && letters.payload.results.length > 0 && (
        <div style={{ marginTop: 18 }}>
          <div className="field-label">{t("Issued before")}</div>
          {letters.payload.results.map(row => (
            <div key={row.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, padding: "6px 0", borderTop: "1px solid var(--outline-v)", fontSize: 13 }}>
              <span style={{ minWidth: 0 }}>
                <strong>{row.name}</strong> · {new Date(row.issued_at).toLocaleDateString()} · {row.issued_by}{row.emailed_to ? ` · ${t("emailed")}` : ""}
              </span>
              <button className="btn btn-ghost btn-sm" disabled={isBusy || row.can_open === false} title={row.can_open === false ? t("This letter shows salary details, which you are not allowed to see.") : undefined} onClick={() => run(() => letters.download(row.id))}><i className="ti ti-download" /> {t("Open")}</button>
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
