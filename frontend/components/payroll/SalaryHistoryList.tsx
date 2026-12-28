"use client";

// Every salary record of an employee, newest first: amounts, the dates it was in force, why and by whom it was recorded, and
// (on request) its earnings, deductions and employer contributions. Replaced records stay listed with their original values.
// A previous salary or historical correction added by mistake can be deleted; the server refuses one that was paid on.

import { useState } from "react";
import CtcBreakdownPreview from "@/app/dashboard/payroll/_components/CtcBreakdownPreview";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { useVisiblePayLines } from "@/hooks/useVisiblePayLines";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { formatDate, type DateSeparator } from "@/lib/formatDate";
import type { EmployeeSalaryConfig } from "@/types/payroll";
import type { CtcPreview } from "@/types/payrollCtc";

const rupees = (amount: string) => `₹${Number(amount).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
const muted = { fontSize: 11, color: "var(--on-variant)" };

function RecordBreakdown({ recordId }: { recordId: string }) {
  const breakdown = useFetch<CtcPreview>(API.payroll.employeeSalaryBreakdown(recordId));
  const visibleLineCodes = useVisiblePayLines();
  return <CtcBreakdownPreview preview={breakdown.data} loading={breakdown.loading} error={breakdown.error} visibleLineCodes={visibleLineCodes} />;
}

interface DeleteSalaryProps {
  recordId: string;
  leavesNoSalary: boolean;
  onDeleted: (message: string) => void;
  onCancel: () => void;
}

/** Asks once, deletes the past salary and passes on the server's message (what was removed, what to recompute). */
function DeletePastSalary({ recordId, leavesNoSalary, onDeleted, onCancel }: DeleteSalaryProps) {
  const t = useT();
  const [isDeleting, setIsDeleting] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    setIsDeleting(true);
    setError("");
    try {
      const response = await clientApi.delete<{ message?: string }>(API.payroll.employeeSalaryDetail(recordId));
      onDeleted(response.data.message ?? "");
    } catch (err: unknown) {
      setError((err as { message?: string } | null)?.message || t("Something went wrong. Please try again."));
      setIsDeleting(false);
    }
  }

  const question = leavesNoSalary
    ? t("Delete this past salary? This employee will then have no salary for its dates. This cannot be undone.")
    : t("Delete this past salary? Payroll will stop using it. This cannot be undone.");
  return (
    <div className={`alert ${error ? "alert-error" : "alert-warn"}`} role="alert" style={{ margin: "8px 0 0", alignItems: "center", flexWrap: "wrap" }}>
      <i className="ti ti-alert-triangle" aria-hidden />
      <span style={{ flex: "1 1 220px" }}>{error || question}</span>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={isDeleting}>{error ? t("Close") : t("Cancel")}</button>
      {!error && (
        <button type="button" className="btn btn-danger btn-sm" onClick={remove} disabled={isDeleting}>
          {isDeleting ? t("Deleting…") : t("Delete")}
        </button>
      )}
    </div>
  );
}

interface Props {
  rows: EmployeeSalaryConfig[];
  /** Called with the server's message after a past salary was deleted; without it nothing can be deleted here. */
  onDeleted?: (message: string) => void;
  /** "/" on the Salary Setup screen, which shows its dates as DD/MM/YYYY; "-" (the app-wide format) elsewhere. */
  dateSeparator?: DateSeparator;
}

export default function SalaryHistoryList({ rows, onDeleted, dateSeparator = "-" }: Props) {
  const t = useT();
  const [openId, setOpenId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const stateLabel = {
    current: t("Current"), scheduled: t("Scheduled"), past: t("Previous"), replaced: t("Replaced"),
  } as const;

  if (rows.length === 0) return <div className="hint">{t("No pay record exists for this employee yet.")}</div>;
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {rows.map(row => {
        const isOpen = openId === row.id;
        const recordedOn = formatDate(row.created_at.slice(0, 10), dateSeparator);
        const changedOn = formatDate(row.updated_at.slice(0, 10), dateSeparator);
        return (
          <li key={row.id} style={{ borderTop: "1px solid var(--outline-v)", padding: "8px 0", opacity: row.state === "replaced" ? 0.7 : 1 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <div>
                <strong>{rupees(row.annual_ctc)}{t("/year")}</strong> · {rupees(row.monthly_ctc)}{t("/month")}
                <span className={`badge ${row.state === "current" ? "badge-success" : "badge-neutral"}`} style={{ marginLeft: 8 }}>{stateLabel[row.state]}</span>
                {row.is_historical_correction && <span className="badge badge-info" style={{ marginLeft: 6 }}>{t("Historical correction")}</span>}
                <div style={muted}>{[row.structure_name, row.reason_display, row.reason_note].filter(Boolean).join(" · ") || "—"}</div>
                <div style={muted}>
                  {row.created_by_name ? t("Added by {name} on {date}", { name: row.created_by_name, date: recordedOn }) : t("Added on {date}", { date: recordedOn })}
                  {row.modified_by_name && changedOn !== recordedOn && <> · {t("Changed by {name} on {date}", { name: row.modified_by_name, date: changedOn })}</>}
                </div>
              </div>
              <div style={{ textAlign: "right", fontSize: 12 }}>
                {row.effective_to
                  ? t("{start} to {end}", { start: formatDate(row.effective_from, dateSeparator), end: formatDate(row.effective_to, dateSeparator) })
                  : row.state === "replaced" ? formatDate(row.effective_from, dateSeparator) : t("{start} onwards", { start: formatDate(row.effective_from, dateSeparator) })}
                <div>
                  <button type="button" className="btn btn-ghost btn-sm" aria-expanded={isOpen} onClick={() => setOpenId(isOpen ? null : row.id)}>
                    {isOpen ? t("Hide details") : t("Show details")}
                  </button>
                  {onDeleted && row.can_delete && deletingId !== row.id && (
                    <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 6, color: "var(--error)" }} onClick={() => setDeletingId(row.id)}>
                      <i className="ti ti-trash" aria-hidden /> {t("Delete")}
                    </button>
                  )}
                </div>
              </div>
            </div>
            {onDeleted && deletingId === row.id && (
              <DeletePastSalary recordId={row.id} leavesNoSalary={!!row.delete_leaves_no_salary} onDeleted={onDeleted} onCancel={() => setDeletingId(null)} />
            )}
            {isOpen && <RecordBreakdown recordId={row.id} />}
          </li>
        );
      })}
    </ul>
  );
}
