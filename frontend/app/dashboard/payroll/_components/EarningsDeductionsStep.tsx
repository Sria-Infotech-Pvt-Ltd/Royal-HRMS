"use client";

import { Fragment, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import ConfirmModal from "@/components/ConfirmModal";
import Pagination from "@/components/shared/Pagination";
import type { EmployeePayslip, PayrollEmployeeSelection, ProcessPayrollResult } from "@/types/payroll";
import type { CycleTotals } from "@/types/payrollCtc";
import EarningsSummaryCards from "./EarningsSummaryCards";
import EarningsTable from "./EarningsTable";
import ComputePayrollCard from "./ComputePayrollCard";

interface Props {
  cycleId: string;
  /** Who the first calculation covers, chosen on the Employees step (only employees with a CTC). null: not chosen. */
  selection: PayrollEmployeeSelection | null;
  /** True only for a historical run calculated with attendance: its loss of pay is shown until it is recomputed. A new run is
   *  attendance free, with no loss of pay, so it has no LOP Days column. */
  isAttendanceBased?: boolean;
  /** After a calculation: the server now stores the run as attendance free, so the wizard reloads it. */
  onCalculated?: () => void;
  onNext: () => void;
  onBack: () => void;
}

interface PayslipPage { results: EmployeePayslip[]; count: number; total_pages: number; totals?: CycleTotals }

const PAGE_SIZE = 25;

export default function EarningsDeductionsStep({ cycleId, selection, isAttendanceBased = false, onCalculated, onNext, onBack }: Props) {
  const t = useT();
  const [processing, setProcessing] = useState(false);
  const [processErr, setProcessErr] = useState<string | null>(null);
  // The last calculation in this visit: who it skipped (null until one runs here).
  const [lastRun, setLastRun]       = useState<{ skipped: string[] } | null>(null);
  const [showRecomputeConfirm, setShowRecomputeConfirm] = useState(false);
  const [page, setPage]             = useState(1);

  // Always fetch payslips — if they already exist (cycle previously computed), show results directly. The totals cover
  // the whole cycle (summed by the server), the rows one page.
  const { data: payslipPage, loading, refetch } =
    useFetch<PayslipPage>(`${API.payroll.cyclePayslips(cycleId)}?page=${page}&page_size=${PAGE_SIZE}`);

  const payslips = payslipPage?.results ?? [];
  const totals = payslipPage?.totals ?? null;
  const processed = lastRun !== null;
  const skipped = lastRun?.skipped ?? [];
  // Show results view if user just computed OR if payslips already existed from a prior run
  const showResults = processed || (payslipPage !== null && payslips.length > 0);

  // The employee choice from the Employees step applies to the first calculation only; Recompute on the results view
  // is always a full reprocess, exactly as before.
  const selectedCount = selection?.codes.size ?? 0;

  async function runProcess(isRecompute: boolean) {
    setShowRecomputeConfirm(false);
    setProcessing(true);
    setProcessErr(null);
    try {
      // The chosen employees are always sent explicitly: they are only people with a CTC, so nobody without one is
      // calculated. With no choice made (the list never loaded), the field is omitted and the server takes everyone
      // eligible, skipping, and naming, anyone without a CTC.
      const body = !isRecompute && selection !== null
        ? { employee_ids: Array.from(selection.codes) }
        : undefined;
      const res = await clientApi.post<{ data: ProcessPayrollResult }>(API.payroll.processCycle(cycleId), body);
      setLastRun({ skipped: res.data.data.skipped ?? [] });
      refetch();
      onCalculated?.();
    } catch (error: unknown) {
      const msg = (error as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? t("Failed to process payroll. Please try again.");
      setProcessErr(msg);
    } finally {
      setProcessing(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>

      {!showResults && (
        <ComputePayrollCard selection={selection} selectedCount={selectedCount} processing={processing}
          processErr={processErr} onCompute={() => runProcess(false)} onBack={onBack} />
      )}

      {/* Results */}
      {showResults && (
        <>
          {isAttendanceBased && (
            <div className="alert alert-warn">
              <i className="ti ti-alert-triangle" />
              <span>{t("This payroll was calculated with attendance-based deductions under the previous payroll rules. Recompute to calculate it from Salary Setup.")}</span>
            </div>
          )}

          {skipped.length > 0 && (
            <div className="alert alert-warn" style={{ alignItems: "flex-start" }}>
              <i className="ti ti-alert-triangle" />
              <span>
                {/* Each name carries the engine's reason in brackets (no CTC, no structure, or a structure whose components
                    start after this cycle), so the text names both places a reason is fixed rather than guessing one. */}
                {skipped.length > 1
                  ? t("{count} employees were skipped: {names}.", { count: skipped.length, names: skipped.join(", ") })
                  : t("{count} employee was skipped: {names}.", { count: skipped.length, names: skipped.join(", ") })}{" "}
                {t("Fix the reason in brackets: the CTC in Payroll → Salary Setup, or the salary structure's components and their Effective From dates in Settings → Payroll Configuration → Salary Structures. Then press Recompute.")}
              </span>
            </div>
          )}

          {totals && totals.outdated_count > 0 && (
            <div className="alert alert-warn" role="alert">
              <i className="ti ti-alert-triangle" />
              <span>{t("{count} payslip(s) were calculated before a configuration change. Press Recompute before validation.", { count: totals.outdated_count })}</span>
            </div>
          )}

          <EarningsSummaryCards totals={totals} />

          <div className="card">
            <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
              <div className="card-title"><i className="ti ti-cash" /> {t("Earnings & Deductions")}</div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button className="btn btn-outline btn-sm" onClick={() => setShowRecomputeConfirm(true)} disabled={processing}>
                  {processing
                    ? <><i className="ti ti-loader-2 animate-spin" /> {t("Recomputing…")}</>
                    : <><i className="ti ti-calculator" /> {t("Recompute")}</>}
                </button>
                {/* Reloads the stored figures; only Recompute calculates (on the server). */}
                <button className="btn btn-outline btn-sm" onClick={refetch} disabled={processing}>
                  <i className="ti ti-refresh" /> {t("Refresh")}
                </button>
              </div>
            </div>

            {processErr && (
              <div className="alert alert-error" style={{ margin: "0 16px 0", borderRadius: 0 }}>
                <i className="ti ti-alert-circle" />
                <span>{processErr}</span>
              </div>
            )}

            {loading && !payslipPage ? (
              <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)" }}>
                <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} />
              </div>
            ) : (
              <>
                <EarningsTable payslips={payslips} totals={totals} isAttendanceBased={isAttendanceBased} />
                {payslips.length === 0 && !loading && (
                  <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>
                    {t("No payslips found. Employees may be missing CTC or salary structure.")}
                  </div>
                )}
                {payslipPage && payslipPage.total_pages > 1 && (
                  <Pagination page={page} totalPages={payslipPage.total_pages} totalCount={payslipPage.count}
                    pageSize={PAGE_SIZE} itemLabel="employees" onPageChange={setPage} />
                )}
              </>
            )}

            <div style={{ padding: "14px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "flex-end", gap: 10 }}>
              <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
              <button className="btn btn-filled" onClick={onNext} disabled={payslips.length === 0}>
                {t("Continue")} <i className="ti ti-arrow-right" />
              </button>
            </div>
          </div>
        </>
      )}

      {!showResults && (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 4 }}>
          <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        </div>
      )}

      {showRecomputeConfirm && (
        <ConfirmModal
          title={t("Recompute payroll?")}
          body={(totals?.payslip_count ?? payslips.length) === 1
            ? t("This recalculates salaries for all {count} employee in this cycle from scratch, overwriting the current figures — including any manual bonus or reimbursement adjustments already made on these payslips. This cannot be undone.", { count: totals?.payslip_count ?? payslips.length })
            : t("This recalculates salaries for all {count} employees in this cycle from scratch, overwriting the current figures — including any manual bonus or reimbursement adjustments already made on these payslips. This cannot be undone.", { count: totals?.payslip_count ?? payslips.length })}
          confirmLabel={t("Recompute")}
          danger
          saving={processing}
          onConfirm={() => runProcess(true)}
          onCancel={() => setShowRecomputeConfirm(false)}
        />
      )}
    </div>
  );
}
