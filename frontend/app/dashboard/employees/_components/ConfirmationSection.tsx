"use client";

// "Confirmation" on the employee's record, for people who may confirm employees: since when, and whether the e-mails went out. The documents
// are not kept here: they are drawn from the templates under Settings each time. Nothing is shown before there is a confirmation.

import { useConfirm } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { useEmployeeConfirmation, type ConfirmationOutcome } from "@/hooks/useEmployeeConfirmation";
import { EMAIL_STATE_LABELS } from "@/lib/confirmation";
import { formatDateSlash } from "@/lib/formatDate";
import type { ConfirmationRecord } from "@/types/confirmation";
import { Row, SectionCard } from "./EmployeeDrawerParts";

/** As wide as its text: the card stretches its children. */
const BUTTON_STYLE = { alignSelf: "flex-start", justifySelf: "start", width: "fit-content" } as const;
const EMAIL_CHIP: Record<ConfirmationRecord["email_state"], string> = { waiting: "warn", sending: "warn", sent: "ok", failed: "crit", interrupted: "crit" };

interface Props {
  employeeCode: string;
  /** The employee has just been confirmed: their ID, type and salary changed. */
  onConfirmed: () => void;
}

export default function ConfirmationSection({ employeeCode, onConfirmed }: Props) {
  const t = useT();
  const confirm = useConfirm();
  const { showToast } = useToast();
  const canConfirm = usePermission("employees.confirm");
  const canSeePay = usePermission("payroll.view");
  const { details, isBusy, applyNow, resend, cancel } = useEmployeeConfirmation(employeeCode, canConfirm);
  const record = details?.confirmation;
  if (!details || !record) return null;

  const report = (outcome: ConfirmationOutcome) => showToast(outcome.message, outcome.isOk ? "success" : "error");

  async function askCancel() {
    const isSure = await confirm({
      title: t("Cancel the scheduled confirmation?"), body: t("The employee stays on probation. You can confirm them again later."),
      confirmLabel: t("Cancel confirmation"), danger: true,
    });
    if (isSure) report(await cancel(t("The confirmation could not be cancelled.")));
  }

  async function askApplyNow() {
    const isSure = await confirm({
      title: t("Confirm this employee now?"), confirmLabel: t("Confirm now"),
      body: t("The employee is confirmed now, gets the new ID and salary, and is sent the documents. They sign in again if their ID changes."),
    });
    if (!isSure) return;
    const outcome = await applyNow(t("The employee could not be confirmed."));
    report(outcome);
    if (outcome.isOk) onConfirmed();
  }

  if (record.status === "scheduled") {
    return (
      <SectionCard title={t("Confirmation")}>
        <Row label={t("Status")} valueNode={<span className="chip warn">{t("Scheduled for {date}", { date: formatDateSlash(record.effective_date) })}</span>} />
        {record.apply_error && <Row label={t("Waiting because")} value={record.apply_error} />}
        {details.can_apply && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="rvbtn pri" disabled={isBusy} onClick={askApplyNow}>{isBusy ? t("Applying…") : t("Confirm now")}</button>
            <button type="button" className="rvbtn" disabled={isBusy} onClick={askCancel}>{t("Cancel confirmation")}</button>
          </div>
        )}
      </SectionCard>
    );
  }
  return (
    <SectionCard title={t("Confirmation")}>
      <Row label={t("Confirmed from")} value={formatDateSlash(record.effective_date)} />
      <Row label={t("E-mail with the documents")} valueNode={<span className={`chip ${EMAIL_CHIP[record.email_state]}`}>{t(EMAIL_STATE_LABELS[record.email_state])}</span>} />
      {record.email_error && <Row label={t("Reason")} value={record.email_error} />}
      {canSeePay && details.can_apply && (
        <button type="button" className="rvbtn" style={BUTTON_STYLE} disabled={isBusy} onClick={async () => report(await resend(t("The letters could not be sent.")))}>
          <i className="ti ti-send" aria-hidden="true" /> {isBusy ? t("Sending…") : record.email_attempts === 0 ? t("Send now") : t("Resend")}
        </button>
      )}
    </SectionCard>
  );
}
