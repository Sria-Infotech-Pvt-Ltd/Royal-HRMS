"use client";

// One new-engine salary slip: period, days, earnings and deductions (prorated amount, full amount, additional amount),
// totals and net pay in words; recalculate / submit / cancel while allowed, and the PDF. A shadow slip is marked as such:
// it is made beside live payroll for comparison and is never paid.

import { useState } from "react";
import { formatDate } from "@/lib/formatDate";
import Modal from "@/components/Modal";
import { useSetupDownload, useSetupSend } from "@/hooks/usePayrollSetup";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { SalarySlip, SlipLine } from "@/types/payrollSetup";
import TaxSheetPanel from "./TaxSheetPanel";
import styles from "./setup.module.css";

interface SlipViewProps { slip: SalarySlip; canEdit: boolean; onClose: () => void; onChanged: (slip: SalarySlip) => void }

function LinesTable({ title, lines }: { title: string; lines: SlipLine[] }) {
  const t = useT();
  return (
    <table className={styles.table}>
      <thead><tr><th>{title}</th><th>{t("Full amount")}</th><th>{t("Additional")}</th><th style={{ textAlign: "right" }}>{t("Amount")}</th></tr></thead>
      <tbody>
        {lines.map(line => (
          <tr key={line.component_code}>
            <td>{line.label} <span className={styles.mono}>{line.component_code}</span>{line.is_statistical && <span className="chip" style={{ marginLeft: 6 }}>{t("Not in totals")}</span>}</td>
            <td className={styles.muted}>{line.default_amount}</td>
            <td className={styles.muted}>{line.additional_amount === "0" ? "—" : line.additional_amount}</td>
            <td style={{ textAlign: "right", fontWeight: 600 }}>{line.amount}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function SlipView({ slip, canEdit, onClose, onChanged }: SlipViewProps) {
  const t = useT();
  const { send, isSending } = useSetupSend();
  const { download, isDownloading } = useSetupDownload();
  const [message, setMessage] = useState("");
  const earnings = slip.lines.filter(line => line.group === "earning");
  const deductions = slip.lines.filter(line => line.group === "deduction");

  async function act(url: string) {
    const result = await send<SalarySlip>("post", url);
    if (result.ok && result.data) { onChanged(result.data); setMessage(result.message); return; }
    setMessage(result.problems.join(" ") || result.message);
  }

  const footer = (
    <>
      {message && <span className="hint" style={{ marginRight: "auto" }}>{message}</span>}
      <button className="btn btn-ghost" type="button" onClick={onClose}>{t("Close")}</button>
      <button className="btn btn-ghost" type="button" disabled={isDownloading} onClick={async () => setMessage(await download(API.payroll.setup.slipPdf(slip.id), "salary-slip.pdf"))}>
        <i className="ti ti-download" /> {t("PDF")}
      </button>
      {canEdit && slip.status === "draft" && <>
        <button className="btn btn-ghost" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.slipRecalculate(slip.id))}>{t("Recalculate")}</button>
        <button className="btn btn-filled" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.slipSubmit(slip.id))}>{t("Submit")}</button>
      </>}
      {canEdit && slip.status === "submitted" && <button className="btn btn-ghost" type="button" disabled={isSending} onClick={() => act(API.payroll.setup.slipCancel(slip.id))}>{t("Cancel slip")}</button>}
    </>
  );

  return (
    <Modal title={<div className="text-[18px] font-bold">{slip.employee_name} <span className={styles.mono}>{slip.employee_code}</span> <span className="chip brand">{t(slip.status_label)}</span></div>}
      onClose={onClose} size="lg" maxWidth={920} footer={footer}>
      <div style={{ display: "grid", gap: 14 }}>
        {slip.is_shadow && <div className="note info"><b>{t("Shadow slip")}</b>{t("Made by the new engine beside live payroll, for comparison only. It is never paid.")}</div>}
        <div className="g3" style={{ fontSize: 13 }}>
          <div><span className={styles.muted}>{t("Period")}</span><br /><b>{formatDate(slip.period_start)} → {formatDate(slip.period_end)}</b></div>
          <div><span className={styles.muted}>{t("Working days / payment days")}</span><br /><b>{slip.total_working_days} / {slip.payment_days}</b></div>
          <div><span className={styles.muted}>{t("Leave without pay / absent")}</span><br /><b>{slip.leave_without_pay} / {slip.absent_days}</b></div>
        </div>
        {slip.segments.length > 1 && (
          <p className="hint">{t("Salary changed during this period:")} {slip.segments.map(part => `${part.start} → ${part.end} (${part.structure}, ${part.payment_days})`).join(" · ")}</p>
        )}
        <LinesTable title={t("EARNINGS")} lines={earnings} />
        <LinesTable title={t("DEDUCTIONS")} lines={deductions} />
        <div className="rrow" style={{ gap: 6 }}>
          <div className="flex items-center justify-between"><span>{t("Gross pay")}</span><b>{slip.gross_pay}</b></div>
          <div className="flex items-center justify-between"><span>{t("Total deductions")}</span><b>{slip.total_deduction}</b></div>
          <div className="flex items-center justify-between" style={{ fontSize: 16 }}><span>{t("Net pay")}</span><b>{slip.rounded_total}</b></div>
          <span className={styles.muted}>{slip.net_pay_in_words}</span>
        </div>
        {slip.has_tax_sheet && <TaxSheetPanel slipId={slip.id} />}
      </div>
    </Modal>
  );
}
