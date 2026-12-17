"use client";

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { EligibleEmployee, EmployeePayslip, PayrollCycle, ProcessPayrollResult, SalaryIssue } from "@/types/payroll";
import PayrollAdjustments from "./PayrollAdjustments";
import PayrollReviewTable from "./PayrollReviewTable";
import PayrollDaysPanel from "./PayrollDaysPanel";

interface Props {
  cycleId: string;
  onNext: () => void;
  onBack: () => void;
}

interface PagedResponse<T> { results: T[]; count: number; }

const fmt = (n: number | string) =>
  `₹${Number(n).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;

const fmtDay = (iso: string | null | undefined) => (iso ? iso.split("-").reverse().join("-") : "");

const who = (rows: SalaryIssue[]) =>
  rows.map(r => `${r.full_name}${r.employee_id ? ` (${r.employee_id})` : ""}`).join(", ");

/** Persistent salary warnings: rebuilt from the server every time the step opens. */
function SalaryIssues({ issues, cycleEnd, computed, included }: {
  issues: SalaryIssue[]; cycleEnd: string; computed: boolean; included: SalaryIssue[];
}) {
  const by = (reason: SalaryIssue["reason"]) => issues.filter(i => i.reason === reason);
  const notAssigned = by("not_assigned");
  const after       = by("effective_after_cycle");
  const noStructure = by("no_structure");
  const recompute   = by("recompute_needed");
  const changed     = by("salary_changed");
  const daysBasis   = by("days_basis_changed");
  const dated = (rows: SalaryIssue[]) =>
    rows.map(r => `${r.full_name}${r.employee_id ? ` (${r.employee_id})` : ""}${r.effective_from ? ` — ${fmtDay(r.effective_from)}` : ""}`).join(", ");
  // Joining / separation dates (LOP & proration rules).
  const leftOut = [
    ["joins_after_cycle", "Joins after this cycle"], ["left_before_cycle", "Last working day before this cycle"],
    ["invalid_employment_dates", "Joining date is after the last working day"],
  ] as const;
  const review = [
    ["joining_date_missing", "Joining date missing — paid for the full cycle"],
    ["separation_pending", "Separation not yet approved — paid for the full cycle"],
    ["final_settlement_review", "Full & Final statement / finance clearance on record — final-month salary is paid here; make sure the Full & Final does not pay it again"],
  ] as const;
  const prorated = [...by("joined_mid_cycle"), ...by("final_month")];
  const action = computed ? "Recompute" : "Compute Salaries";
  const end = fmtDay(cycleEnd);
  return (
    <>
      {included.length > 0 && (
        <div className="alert alert-success" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-circle-check" />
          <span>Included / updated after Recompute: {who(included)}.</span>
        </div>
      )}
      {notAssigned.length > 0 && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-alert-triangle" />
          <span>
            <strong>Salary structure not assigned</strong> — {notAssigned.length} employee{notAssigned.length > 1 ? "s" : ""} will
            not be paid in this cycle: {who(notAssigned)}. Assign the salary in Payroll → Salary Setup with an Effective From on
            or before {end} if it applies to this period, then {action}.
          </span>
        </div>
      )}
      {after.length > 0 && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-calendar-exclamation" />
          <span>
            <strong>Salary assigned, but effective after this cycle ends ({end})</strong> —{" "}
            {after.map(r => `${r.full_name}${r.employee_id ? ` (${r.employee_id})` : ""} from ${fmtDay(r.effective_from)}`).join(", ")}.
            Payroll uses the salary in force on the cycle end date, so {after.length > 1 ? "they are" : "this employee is"} not
            paid in this cycle. If the date was chosen by mistake, use <strong>Correct date</strong> in Payroll → Salary Setup
            (a date on or before {end}, with a reason), then {action}.
          </span>
        </div>
      )}
      {noStructure.length > 0 && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-alert-triangle" />
          <span>
            <strong>No salary structure applies</strong> — {who(noStructure)}. Choose a salary structure for them in
            Salary Setup, then {action}.
          </span>
        </div>
      )}
      {changed.length > 0 && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-refresh-alert" />
          <span>
            <strong>Salary information has changed since the last payroll computation.</strong> Please Recompute payroll
            to update the salary: {who(changed)}.
          </span>
        </div>
      )}
      {leftOut.some(([k]) => by(k).length > 0) && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-user-x" />
          <span>
            <strong>Not paid in this cycle — check the dates in the employee profile / separation.</strong>
            {leftOut.filter(([k]) => by(k).length > 0).map(([k, label]) => (
              <span key={k} style={{ display: "block" }}>{label}: {dated(by(k))}.</span>
            ))}
          </span>
        </div>
      )}
      {review.some(([k]) => by(k).length > 0) && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-calendar-exclamation" />
          <span>
            <strong>Please review.</strong>
            {review.filter(([k]) => by(k).length > 0).map(([k, label]) => (
              <span key={k} style={{ display: "block" }}>{label}: {dated(by(k))}.</span>
            ))}
          </span>
        </div>
      )}
      {prorated.length > 0 && (
        <div className="alert alert-info" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-info-circle" />
          <span>
            <strong>Paid for part of the cycle</strong> (joined or last working day in this cycle; the days outside are a
            separate &quot;Not employed days&quot; deduction, not LOP): {dated(prorated)}.
          </span>
        </div>
      )}
      {daysBasis.length > 0 && (
        <div className="alert alert-warn" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-refresh-alert" />
          <span>
            <strong>Salary Days Basis, LOP deduction, salary proration method or earned-salary rounding changed for
            the branch after this payroll was computed.</strong> The payslips still use the previous setting. Recompute payroll to apply it: {who(daysBasis)}.
          </span>
        </div>
      )}
      {recompute.length > 0 && (
        <div className="alert alert-info" style={{ alignItems: "flex-start", textAlign: "left" }}>
          <i className="ti ti-info-circle" />
          <span>
            <strong>Salary structure assigned successfully.</strong> Please Recompute payroll to include{" "}
            {recompute.length > 1 ? "these employees" : "this employee"}: {who(recompute)}.
          </span>
        </div>
      )}
    </>
  );
}

export default function EarningsDeductionsStep({ cycleId, onNext, onBack }: Props) {
  const [processing, setProcessing] = useState(false);
  const [processed, setProcessed]   = useState(false);
  const [processErr, setProcessErr] = useState<string | null>(null);
  // Employees flagged before the last successful (Re)compute, to confirm who got included.
  const [flaggedBefore, setFlaggedBefore] = useState<SalaryIssue[] | null>(null);
  const [zeroGross, setZeroGross]   = useState<string[]>([]);
  // Adjustments added / deleted in this step since the last (Re)compute.
  const [adjustmentsChanged, setAdjustmentsChanged] = useState(false);
  const [showAdjustments, setShowAdjustments] = useState(false);
  const [showDays, setShowDays] = useState(false);
  const [daysChanged, setDaysChanged] = useState(false);
  const { data: cycle } = useFetch<PayrollCycle>(API.payroll.cycle(cycleId));
  // Processing reads adjustments for the month of the cycle start.
  const payrollMonth = cycle?.cycle_start ? cycle.cycle_start.slice(0, 7) : null;

  // Always fetch payslips — if they already exist (cycle previously computed), show results directly.
  const { data: payslipPage, loading, refetch } =
    useFetch<PagedResponse<EmployeePayslip>>(API.payroll.cyclePayslips(cycleId));

  const payslips = payslipPage?.results ?? [];
  // Show results view if user just computed OR if payslips already existed from a prior run
  const showResults = processed || (payslipPage !== null && payslips.length > 0);

  // Eligible-employee selection — only relevant before the first compute; the
  // Recompute button on the results view below is unchanged (always a full
  // reprocess, exactly as before this feature existed). Also loaded on the
  // results view for the salary warnings (fresh each time the step opens).
  const { data: eligibleData, refetch: refetchEligible } = useFetch<{
    results: EligibleEmployee[]; count: number;
    cycle_end?: string; recompute_allowed?: boolean; salary_issues?: SalaryIssue[];
  }>(API.payroll.eligibleEmployees(cycleId));
  const eligible = eligibleData?.results ?? [];
  const salaryIssues = eligibleData?.recompute_allowed ? (eligibleData.salary_issues ?? []) : [];
  const issueIds = new Set(salaryIssues.map(i => i.id));
  const includedNow = (flaggedBefore ?? []).filter(i => !issueIds.has(i.id));
  const [selectedIds, setSelectedIds] = useState<Set<string> | null>(null);

  // Default: everyone selected, the moment the eligible list arrives —
  // matches "HR opens payroll processing → all eligible employees are
  // already selected" exactly.
  useEffect(() => {
    if (eligibleData && selectedIds === null) {
      setSelectedIds(new Set(eligibleData.results.map(e => e.employee_id)));
    }
  }, [eligibleData, selectedIds]);

  const selectedCount = selectedIds?.size ?? 0;
  const allSelected = selectedIds !== null && eligible.length > 0 && selectedCount === eligible.length;

  function toggleEmployee(code: string) {
    setSelectedIds(prev => {
      const next = new Set(prev ?? []);
      if (next.has(code)) next.delete(code); else next.add(code);
      return next;
    });
  }

  function toggleSelectAll() {
    setSelectedIds(allSelected ? new Set() : new Set(eligible.map(e => e.employee_id)));
  }

  async function runProcess() {
    setProcessing(true);
    setProcessErr(null);
    try {
      // Send an explicit employee_ids list only when HR has deliberately
      // narrowed the selection — "everyone selected" (including before the
      // eligible list has even loaded, e.g. Recompute) omits the field
      // entirely, preserving the exact original all-eligible-employees
      // backend behavior rather than freezing a possibly-stale employee list.
      const body = selectedIds !== null && !allSelected
        ? { employee_ids: Array.from(selectedIds) }
        : undefined;
      const res = await clientApi.post<{ data: ProcessPayrollResult }>(API.payroll.processCycle(cycleId), body);
      setZeroGross(res.data.data.zero_gross ?? []);
      setAdjustmentsChanged(false);
      setDaysChanged(false);
      setFlaggedBefore(salaryIssues);
      setProcessed(true);
      refetch();
      refetchEligible();
    } catch (error: unknown) {
      const msg = (error as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? "Failed to process payroll. Check that the cycle is approved.";
      setProcessErr(msg);
    } finally {
      setProcessing(false);
    }
  }

  const totalGross = payslips.reduce((s, p) => s + Number(p.gross_earnings), 0);
  const totalDed   = payslips.reduce((s, p) => s + Number(p.total_deductions), 0);
  const totalNet   = payslips.reduce((s, p) => s + Number(p.net_pay), 0);
  const totalPayable = payslips.reduce((s, p) => s + Number(p.amount_payable ?? p.net_pay), 0);
  const negativeNet = payslips.filter(p => Number(p.net_pay) < 0);
  // Draft-stage only: the same rule that allows Recompute (backend-enforced).
  const editable = eligibleData?.recompute_allowed !== false;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>

      {/* Process trigger card */}
      {!showResults && (
        <div className="card">
          <div className="card-body" style={{ textAlign: "center", padding: "40px 20px" }}>
            <i className="ti ti-calculator" style={{ fontSize: 44, color: "var(--primary)", display: "block", marginBottom: 12 }} />
            <h3 style={{ marginBottom: 8, color: "var(--on-bg)" }}>Compute Payroll</h3>
            <p style={{ color: "var(--on-variant)", marginBottom: 20, maxWidth: 440, margin: "0 auto 20px" }}>
              This will calculate salaries for all eligible employees using their CTC, salary structure, and statutory rules for each branch.
            </p>

            {eligible.length > 0 && (
              <div style={{ textAlign: "left", maxWidth: 440, margin: "0 auto 20px", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)" }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "10px 14px", borderBottom: "1px solid var(--outline-v)" }}>
                  <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 600, cursor: "pointer" }}>
                    <input type="checkbox" checked={allSelected} onChange={toggleSelectAll} />
                    Select All
                  </label>
                  <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
                    Selected: {selectedCount} of {eligible.length} employees
                  </span>
                </div>
                <div style={{ maxHeight: 220, overflowY: "auto" }}>
                  {eligible.map(emp => (
                    <label
                      key={emp.employee_id}
                      style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 14px", fontSize: 13, cursor: "pointer", borderBottom: "1px solid var(--outline-v)" }}
                    >
                      <input
                        type="checkbox"
                        checked={selectedIds?.has(emp.employee_id) ?? false}
                        onChange={() => toggleEmployee(emp.employee_id)}
                      />
                      <span style={{ flex: 1 }}>{emp.full_name}</span>
                      <span style={{ color: "var(--on-variant)", fontSize: 12 }}>{emp.department}</span>
                    </label>
                  ))}
                </div>
              </div>
            )}

            {salaryIssues.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 8, maxWidth: 640, margin: "0 auto 16px" }}>
                <SalaryIssues issues={salaryIssues} cycleEnd={eligibleData?.cycle_end ?? ""} computed={false} included={[]} />
              </div>
            )}

            {processErr && (
              <div className="alert alert-error" style={{ marginBottom: 16, textAlign: "left" }}>
                <i className="ti ti-alert-circle" />
                <span>{processErr}</span>
              </div>
            )}

            {eligible.length > 0 && selectedCount === 0 && (
              <div className="alert alert-warn" style={{ marginBottom: 16, textAlign: "left" }}>
                <i className="ti ti-alert-triangle" />
                <span>Select at least one employee to process.</span>
              </div>
            )}

            <button
              className="btn btn-filled"
              onClick={runProcess}
              // The "must select someone" guard only applies once we actually
              // have a non-empty eligible list to select from — an empty/not-
              // yet-loaded list falls back to the original disabled={processing}
              // behavior rather than a permanently-disabled button.
              disabled={processing || (eligible.length > 0 && selectedCount === 0)}
              style={{ minWidth: 180 }}
            >
              {processing
                ? <><i className="ti ti-loader-2 animate-spin" /> Computing…</>
                : <><i className="ti ti-calculator" /> Compute Salaries</>}
            </button>
          </div>
        </div>
      )}

      {/* Results */}
      {showResults && (
        <>
          {zeroGross.length > 0 && (
            <div className="alert alert-warn" style={{ alignItems: "flex-start" }}>
              <i className="ti ti-alert-triangle" />
              <span>
                {zeroGross.length} payslip{zeroGross.length > 1 ? "s" : ""} came to ₹0 although a CTC is set: {zeroGross.join(", ")}.
                Their salary components produced no amount (for example a &ldquo;% of Basic&rdquo; component with nothing on the Basic
                payslip line). Fix the salary in Payroll → Salary Setup and reprocess — the salary transfer can&apos;t be confirmed until then.
              </span>
            </div>
          )}
          <SalaryIssues issues={salaryIssues} cycleEnd={eligibleData?.cycle_end ?? ""} computed included={includedNow} />
          {negativeNet.length > 0 && (
            <div className="alert alert-error" style={{ alignItems: "flex-start" }}>
              <i className="ti ti-alert-circle" />
              <span>
                <strong>Negative net pay</strong> — deductions exceed earnings for {negativeNet.length} employee
                {negativeNet.length > 1 ? "s" : ""}: {negativeNet.map(p => `${p.employee_name}${p.employee_id_code ? ` (${p.employee_id_code})` : ""}`).join(", ")}.
                Review their payroll days and deductions, then Recompute. Payslips can&apos;t be dispatched, the salary
                transfer confirmed or the cycle marked paid until this is fixed.
              </span>
            </div>
          )}
          {daysChanged && (
            <div className="alert alert-info" style={{ alignItems: "flex-start" }}>
              <i className="ti ti-refresh-alert" />
              <span>Payroll days changed. If attendance approvals were reset, get them approved again; then
                <strong> Recompute</strong> to apply the days to the payslips below.</span>
            </div>
          )}
          {adjustmentsChanged && (
            <div className="alert alert-info" style={{ alignItems: "flex-start" }}>
              <i className="ti ti-refresh-alert" />
              <span>Adjustments changed. <strong>Recompute</strong> to apply them to the payslips below.</span>
            </div>
          )}

          {/* Summary row */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 16 }}>
            <div className="stat-card">
              <div className="stat-label">Total Gross Earnings</div>
              <div className="stat-value" style={{ color: "var(--primary)" }}>{fmt(totalGross)}</div>
              <div className="stat-sub">{payslips.length} employees</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Total Deductions</div>
              <div className="stat-value" style={{ color: "var(--error)" }}>{fmt(totalDed)}</div>
              <div className="stat-sub">LOP + statutory + other deductions</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Net Payable</div>
              <div className="stat-value" style={{ color: "var(--success)" }}>{fmt(totalNet)}</div>
              <div className="stat-sub">Gross − Deductions{negativeNet.length > 0 ? ` · ${negativeNet.length} negative` : ""}
                {Math.abs(totalPayable - totalNet) >= 0.005 ? ` · Final payable ${fmt(totalPayable)}` : ""}</div>
            </div>
          </div>

          {/* Additions / arrears / deductions for this payroll month — the existing
              Payroll Adjustments feature and API, shown inside the run. */}
          {showAdjustments && payrollMonth && (
            <div className="card">
              <div className="card-header">
                <div className="card-title"><i className="ti ti-adjustments-alt" /> Adjustments for this run</div>
              </div>
              <div className="card-body">
                <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 12 }}>
                  Additions and arrears are added to Gross Earnings; deductions to Total Deductions. Changes apply to the
                  payslips when you Recompute{editable ? "" : " — this run is past the draft stage, so it is read-only here"}.
                </div>
                <PayrollAdjustments fixedMonth={payrollMonth} editable={editable}
                  onChanged={() => setAdjustmentsChanged(true)} />
              </div>
            </div>
          )}

          {showDays && (
            <div className="card">
              <div className="card-header">
                <div className="card-title"><i className="ti ti-calendar-stats" /> Payroll days for this run</div>
              </div>
              <div className="card-body">
                <PayrollDaysPanel cycleId={cycleId} onChanged={() => { setDaysChanged(true); refetchEligible(); }} />
              </div>
            </div>
          )}

          {/* Payroll review */}
          <div className="card">
            <div className="card-header">
              <div className="card-title"><i className="ti ti-cash" /> Payroll Review</div>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn btn-outline btn-sm" onClick={runProcess} disabled={processing}>
                  {processing
                    ? <><i className="ti ti-loader-2 animate-spin" /> Recomputing…</>
                    : <><i className="ti ti-calculator" /> Recompute</>}
                </button>
                <button className="btn btn-outline btn-sm" onClick={() => setShowDays(v => !v)} aria-expanded={showDays}>
                  <i className="ti ti-calendar-stats" /> {showDays ? "Hide" : ""} Payroll days
                </button>
                {payrollMonth && (
                  <button className="btn btn-outline btn-sm" onClick={() => setShowAdjustments(v => !v)} aria-expanded={showAdjustments}>
                    <i className="ti ti-adjustments-alt" /> {showAdjustments ? "Hide" : "Earnings / deductions"} adjustments
                  </button>
                )}
                <button className="btn btn-outline btn-sm" onClick={() => { refetch(); refetchEligible(); }} disabled={processing}>
                  <i className="ti ti-refresh" /> Refresh
                </button>
              </div>
            </div>

            {processErr && (
              <div className="alert alert-error" style={{ margin: "0 16px 0", borderRadius: 0 }}>
                <i className="ti ti-alert-circle" />
                <span>{processErr}</span>
              </div>
            )}

            {loading ? (
              <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)" }}>
                <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 24 }} />
              </div>
            ) : (
              <div>
                <PayrollReviewTable payslips={payslips} />
                {payslips.length === 0 && !loading && (
                  <div style={{ padding: "32px", textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>
                    No payslips found. Employees may be missing CTC or salary structure.
                  </div>
                )}
              </div>
            )}

            <div style={{ padding: "14px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "flex-end", gap: 10 }}>
              <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> Back</button>
              <button className="btn btn-filled" onClick={onNext} disabled={payslips.length === 0}>
                Continue <i className="ti ti-arrow-right" />
              </button>
            </div>
          </div>
        </>
      )}

      {!showResults && (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 4 }}>
          <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> Back</button>
        </div>
      )}
    </div>
  );
}
