"use client";

// The last look before an employee is confirmed: this is a one-way step, so everything it does is listed once more.

import { useT } from "@/hooks/useI18n";
import { DOCUMENT_LABELS, formatRupees } from "@/lib/confirmation";
import { formatRecordDate } from "@/lib/performAction";
import type { ProbationConfirmation } from "@/hooks/useProbationConfirmation";
import type { ConfirmationPlan } from "@/types/confirmation";

interface Props { confirmation: ProbationConfirmation; plan: ConfirmationPlan; effectiveFrom: string }

/** Only for a date that is still to come: do it now, which is what Apply means, or wait for that day. */
function WhenChoice({ confirmation, date }: { confirmation: ProbationConfirmation; date: string }) {
  const t = useT();
  const choices: [boolean, string][] = [
    [false, t("Now: the permanent ID, the employment type and the documents follow at once. The new salary counts from {date}.", { date })],
    [true, t("On {date}: nothing changes until then. You can cancel it before that day.", { date })],
  ];
  return (
    <fieldset className="f" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend style={{ fontWeight: 600 }}>{t("When should this happen?")}</legend>
      {choices.map(([waits, label]) => (
        <label key={String(waits)} style={{ display: "flex", gap: 8, alignItems: "flex-start", cursor: "pointer", marginTop: 6 }}>
          <input type="radio" name="confirm-when" style={{ marginTop: 3, flexShrink: 0 }} checked={confirmation.isWaiting === waits} onChange={() => confirmation.setWait(waits)} />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}

export default function ConfirmationReview({ confirmation, plan, effectiveFrom }: Props) {
  const t = useT();
  const { employee, breakup } = plan;
  const rows: [string, string][] = [
    [t("Employee"), `${employee.name} · ${employee.employee_id}`],
    [t("Effective date"), formatRecordDate(effectiveFrom)],
    [t("Employee status"), employee.employment_status === "confirmed" ? t("Confirmed") : `${t("Probation")} → ${t("Confirmed")}`],
    [t("Employment type"), `${t(employee.employment_type || "—")} → ${t("Permanent")}`],
    [t("Employee ID"), plan.gets_new_id ? t("{id} → a new permanent ID, given when this is applied", { id: employee.employee_id || "—" }) : employee.employee_id],
    [t("Designation"), employee.designation],
    [t("Salary structure"), plan.structure],
    ...(breakup ? [
      [t("Annual CTC"), formatRupees(breakup.summary.annual_ctc)], [t("Monthly gross pay"), formatRupees(breakup.summary.gross_monthly)],
    ] as [string, string][] : []),
    [t("Documents"), plan.documents.map(kind => t(DOCUMENT_LABELS[kind])).join(", ")],
    [t("E-mailed to"), employee.email],
  ];
  return (
    <>
      <div className="sechead">{t("CHECK BEFORE YOU CONFIRM")}</div>
      <div className="rvcard">
        <div className="kvlist">
          {rows.map(([label, value]) => <div className="kv" key={label}><span>{label}</span><b>{value}</b></div>)}
        </div>
      </div>
      {confirmation.isLater && <WhenChoice confirmation={confirmation} date={formatRecordDate(effectiveFrom)} />}
      <div className="note warn">
        <div>
          <b>{t("This cannot be undone")}</b>
          {confirmation.isWaiting
            ? t("Nothing changes until {date}. On that day the employee is confirmed, gets the new ID and salary, and is sent the documents. You can cancel it before then.", { date: formatRecordDate(effectiveFrom) })
            : t("The employee is confirmed now, gets the new ID and salary, and is sent the documents. They sign in again if their ID changes.")}
        </div>
      </div>
    </>
  );
}
