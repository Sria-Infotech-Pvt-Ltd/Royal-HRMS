"use client";

// Payroll Run → Earnings & Deductions: review of the SAVED payslips. Nothing is
// recalculated here — every figure is a stored payslip value (the same ones the
// payroll register, wage slip and bank file use). Compact by default; column
// groups and the per-employee detail show the rest.

import { Fragment, useMemo, useState } from "react";
import type { EmployeePayslip } from "@/types/payroll";
import { SALARY_DAYS_BASIS_LABELS } from "@/types/payroll";
import { adjustmentRows, amountPayable, componentRows, earnedRows, monthDays, paidDays } from "@/lib/payslipLayout";
import TablePager, { usePagedRows } from "@/components/payroll/TablePager";

const num = (v: unknown) => {
  const n = Number(v ?? 0);
  return Number.isFinite(n) ? n : 0;
};
export const inr = (v: unknown) =>
  `₹${num(v).toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
const days = (v: unknown) => num(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });
/** "2026-11-16" → "16 Nov". */
const fmtDay = (iso: string) => {
  const t = new Date(`${iso}T00:00:00`);
  return Number.isNaN(t.getTime()) ? iso : t.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
};

type Group = "days" | "salary" | "deductions" | "employer" | "ctc";
const GROUPS: { key: Group; label: string }[] = [
  { key: "days", label: "Payroll days" },
  { key: "salary", label: "Salary & additions" },
  { key: "deductions", label: "Deductions" },
  { key: "employer", label: "Employer contributions" },
  { key: "ctc", label: "CTC & payment" },
];
const GROUP_COLS: Record<Group, number> = { days: 4, salary: 7, deductions: 6, employer: 5, ctc: 5 };
type Filter = "all" | "lop" | "negative" | "adjusted";

const employerTotal = (p: EmployeePayslip) => num(p.pf_employer) + num(p.esi_employer) + num(p.lwf_employer);
// Employee + employer PF (the PF remitted for the employee); employer PF is never deducted from net.
const totalPf = (p: EmployeePayslip) => num(p.pf_employee) + num(p.pf_employer);
const otherEarnings = (p: EmployeePayslip) =>
  Object.values(p.other_earnings ?? {}).reduce((a, v) => a + num(v), 0);
const additions = (p: EmployeePayslip) => num(p.bonus) + num(p.reimbursements) + num(p.adjustments_earning);
const monthlyGross = (p: EmployeePayslip) => p.monthly_gross != null ? num(p.monthly_gross)
  : componentRows(p).reduce((a, r) => a + r.amount, 0);
/** Earned for the pay days: saved (component-wise branches and newer payslips), else monthly − LOP − not employed. */
const earnedGross = (p: EmployeePayslip) => p.earned_gross != null ? num(p.earned_gross)
  : monthlyGross(p) - num(p.lop_deduction) - num((p.other_deductions ?? {})["Not employed days (pro-rata)"]);
const otherDeductions = (p: EmployeePayslip) =>
  Object.values(p.other_deductions ?? {}).reduce((a, v) => a + num(v), 0) + num(p.adjustments_deduction);
const manualDays = (p: EmployeePayslip) => p.day_breakdown?.lop_source === "manual" || p.day_breakdown?.lop_source === "import";

function Line({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div style={{ display: "flex", justifyContent: "space-between", gap: 12, marginBottom: 4, fontSize: 13 }}>
      <span style={{ color: "var(--on-variant)" }}>{label}</span>
      <span style={{ color: tone ?? "var(--on-bg)", fontVariantNumeric: "tabular-nums" }}>{value}</span>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: "0.04em", marginBottom: 8 }}>
        {title}
      </div>
      {children}
    </div>
  );
}

/** Per-employee detail: days, earnings, deductions, employer, payment. */
export function PayslipReviewDetail({ p }: { p: EmployeePayslip }) {
  const d = p.day_breakdown;
  const att = d?.attendance;
  const basis = SALARY_DAYS_BASIS_LABELS[(d?.salary_days_basis ?? p.salary_days_basis ?? "working_days") as keyof typeof SALARY_DAYS_BASIS_LABELS];
  const earned = earnedRows(p);
  const earnAdds = adjustmentRows(p, "earning");
  const dedAdds = adjustmentRows(p, "deduction");
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 20, padding: "16px 20px" }}>
      <Section title="Payroll days">
        <Line label="Salary days basis" value={basis ?? "—"} />
        <Line label="Month / salary days" value={days(monthDays(p))} />
        {d && num(d.not_employed_days) > 0 && <Line label="Not employed (joining / leaving)" value={days(d.not_employed_days)} />}
        {d && <Line label="Eligible days" value={days(d.eligible_days)} />}
        <Line label="Working days" value={days(p.total_working_days)} />
        {att && (
          <>
            <Line label="Present (incl. late)" value={days(att.present)} />
            {att.late > 0 && <Line label="  of which late" value={days(att.late)} />}
            <Line label="Weekly offs" value={days(att.weekly_off)} />
            <Line label="Holidays" value={days(att.holiday)} />
            <Line label="Paid leave" value={days(att.paid_leave)} />
            {att.half_day > 0 && <Line label="Half days" value={days(att.half_day)} />}
            {att.absent > 0 && <Line label="Absent" value={days(att.absent)} />}
            {att.incomplete > 0 && <Line label="Incomplete" value={days(att.incomplete)} />}
            {att.no_record > 0 && <Line label="No attendance record" value={days(att.no_record)} tone="var(--warning, #b7791f)" />}
          </>
        )}
        <Line label={d && !d.lop_deducted ? "LOP days (recorded, not deducted)" : "LOP days"} value={days(p.lop_days)}
          tone={num(p.lop_days) > 0 ? "var(--error)" : undefined} />
        {manualDays(p) && (
          <div style={{ fontSize: 11, color: "var(--warning, #b7791f)", marginBottom: 4 }}>
            Entered in Payroll Days ({d?.lop_source === "import" ? "Excel import" : "manual"}) — attendance LOP was {days(d?.attendance_lop_days)}
          </div>
        )}
        {d?.lop_split && !manualDays(p) && (
          <div style={{ fontSize: 11, color: "var(--outline)", marginBottom: 4 }}>
            Attendance {days(d.lop_split.attendance_lop_days)} · Unpaid leave {days(d.lop_split.leave_lop_days)} · Late marks {days(d.lop_split.late_lop_days)}
          </div>
        )}
        <Line label="Paid days" value={days(paidDays(p))} tone="var(--success)" />
        {!att && (
          <div style={{ fontSize: 11, color: "var(--outline)" }}>
            Attendance counts are saved when payroll is computed — Recompute this run to show them.
          </div>
        )}
      </Section>

      <Section title={earned ? "Earnings (monthly → earned)" : "Earnings (monthly salary)"}>
        {earned
          ? earned.map(r => <Line key={r.label} label={r.label} value={`${inr(r.monthly)} → ${inr(r.earned)}`} />)
          : componentRows(p).map(r => <Line key={r.label} label={r.label} value={inr(r.amount)} />)}
        {num(p.bonus) > 0 && <Line label="Bonus" value={inr(p.bonus)} />}
        {num(p.reimbursements) > 0 && <Line label="Reimbursements" value={inr(p.reimbursements)} />}
        {earnAdds.map((r, i) => <Line key={`a${i}`} label={`${r.label} (addition)`} value={inr(r.amount)} />)}
        <div style={{ borderTop: "1px solid var(--outline-v)", marginTop: 6, paddingTop: 6 }}>
          <Line label="Gross earnings" value={inr(p.gross_earnings)} tone="var(--success)" />
        </div>
        <div style={{ fontSize: 11, color: "var(--outline)" }}>
          {earned
            ? "Component-wise earned salary: each component × pay days ÷ month days (no separate LOP deduction)."
            : "Components at their monthly value; LOP is shown as a deduction."}
        </div>
        {d?.salary_split && d.salary_split.length > 1 && (
          <div style={{ fontSize: 11, color: "var(--warning, #b7791f)", marginTop: 6 }}>
            Salary revised this month — monthly amounts above combine both salaries by days:
            {d.salary_split.map(s => (
              <div key={s.from}>
                {fmtDay(s.from)} – {fmtDay(s.to)}: {s.days} days at {inr(s.monthly_gross)}/month
              </div>
            ))}
          </div>
        )}
      </Section>

      <Section title="Deductions">
        {[
          ["LOP deduction", p.lop_deduction],
          ["PF (employee)", p.pf_employee],
          ["ESI (employee)", p.esi_employee],
          ["Professional tax", p.pt_deduction],
          ["LWF (employee)", p.lwf_employee],
          ...Object.entries(p.other_deductions ?? {}).map(([k, v]) => [k, String(v)]),
        ].filter(([, v]) => num(v) !== 0).map(([label, v]) => (
          <Line key={label as string} label={label as string} value={inr(v)} tone="var(--error)" />
        ))}
        {dedAdds.map((r, i) => <Line key={`d${i}`} label={r.label} value={inr(r.amount)} tone="var(--error)" />)}
        <div style={{ borderTop: "1px solid var(--outline-v)", marginTop: 6, paddingTop: 6 }}>
          <Line label="Total deductions" value={inr(p.total_deductions)} tone="var(--error)" />
        </div>
      </Section>

      <Section title="Employer (not deducted) · Payment">
        <Line label="PF (employer)" value={inr(p.pf_employer)} />
        <Line label="ESI (employer)" value={inr(p.esi_employer)} />
        <Line label="LWF (employer)" value={inr(p.lwf_employer)} />
        <Line label="Total employer contribution" value={inr(employerTotal(p))} />
        <Line label="Total PF (employee + employer)" value={inr(totalPf(p))} />
        <Line label="Configured monthly CTC" value={inr(p.monthly_ctc)} />
        {p.earned_ctc != null && <Line label="Earned CTC" value={inr(p.earned_ctc)} />}
        <div style={{ marginTop: 10, padding: "8px 12px", borderRadius: "var(--radius)",
          background: num(p.net_pay) < 0 ? "rgba(186,26,26,0.08)" : "rgba(27,138,107,0.06)" }}>
          <div style={{ fontSize: 11, color: "var(--on-variant)" }}>
            {inr(p.gross_earnings)} − {inr(p.total_deductions)} =
          </div>
          <div style={{ fontWeight: 800, fontSize: 18, color: num(p.net_pay) < 0 ? "var(--error)" : "var(--success)" }}>
            {inr(p.net_pay)}
          </div>
          {num(p.net_pay) < 0 && (
            <div style={{ fontSize: 11, color: "var(--error)" }}>
              Negative net pay — correct the days or deductions and Recompute; it can&apos;t be dispatched or paid.
            </div>
          )}
          {(num(p.pa_withheld) > 0 || num(p.pa_released) > 0) && (
            <div style={{ fontSize: 12, marginTop: 4 }}>
              {num(p.pa_withheld) > 0 && <div>Less: Performance Allowance withheld {inr(p.pa_withheld)}</div>}
              {num(p.pa_released) > 0 && <div>Add: Performance Allowance released {inr(p.pa_released)}</div>}
              {p.pa_outstanding != null && <div>PA outstanding after this month {inr(p.pa_outstanding)}</div>}
            </div>
          )}
          {Math.abs(amountPayable(p) - num(p.net_pay)) >= 0.005 && (
            <div style={{ fontSize: 12, marginTop: 4 }}>Final payable <strong>{inr(amountPayable(p))}</strong></div>
          )}
        </div>
      </Section>
    </div>
  );
}

export default function PayrollReviewTable({ payslips }: { payslips: EmployeePayslip[] }) {
  const [groups, setGroups] = useState<Set<Group>>(new Set());
  const [filter, setFilter] = useState<Filter>("all");
  const [expanded, setExpanded] = useState<string | null>(null);

  const rows = useMemo(() => payslips.filter(p =>
    filter === "lop" ? num(p.lop_days) > 0
      : filter === "negative" ? num(p.net_pay) < 0
        : filter === "adjusted" ? num(p.adjustments_earning) !== 0 || num(p.adjustments_deduction) !== 0
          : true), [payslips, filter]);
  // 20 rows per page on screen; the Total row and counts use every (filtered) row.
  const paged = usePagedRows(rows);

  const show = (g: Group) => groups.has(g);
  const toggle = (g: Group) => setGroups(prev => {
    const next = new Set(prev);
    if (next.has(g)) next.delete(g); else next.add(g);
    return next;
  });
  const sum = (f: (p: EmployeePayslip) => number) => rows.reduce((a, p) => a + f(p), 0);
  const negatives = payslips.filter(p => num(p.net_pay) < 0).length;
  const colCount = 5 + GROUPS.reduce((a, g) => a + (show(g.key) ? GROUP_COLS[g.key] : 0), 0) + 1;
  const right = { textAlign: "right" as const };

  return (
    <>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", padding: "10px 16px", borderBottom: "1px solid var(--outline-v)" }}>
        <span style={{ fontSize: 12, color: "var(--on-variant)" }}>Columns:</span>
        {GROUPS.map(g => (
          <button key={g.key} type="button" className={`btn btn-sm ${show(g.key) ? "btn-filled" : "btn-outline"}`}
            aria-pressed={show(g.key)} onClick={() => toggle(g.key)}>
            {g.label}
          </button>
        ))}
        <span style={{ fontSize: 12, color: "var(--on-variant)", marginLeft: 12 }}>Show:</span>
        <select className="field-input" style={{ width: 200 }} value={filter} aria-label="Filter employees"
          onChange={e => setFilter(e.target.value as Filter)}>
          <option value="all">All employees ({payslips.length})</option>
          <option value="lop">With LOP days</option>
          <option value="adjusted">With additions / deductions</option>
          <option value="negative">Negative net pay ({negatives})</option>
        </select>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Employee</th>
              <th style={right}>Paid days</th>
              {show("days") && <>
                <th style={right}>Salary days</th>
                <th style={right}>Not employed</th>
                <th style={right}>Eligible</th>
                <th style={right}>LOP days</th>
              </>}
              {show("salary") && <>
                <th style={right}>Basic</th>
                <th style={right}>HRA</th>
                <th style={right}>Spl. allow.</th>
                <th style={right}>Other</th>
                <th style={right}>Monthly gross</th>
                <th style={right}>Earned gross</th>
                <th style={right}>Bonus / reimb. / additions</th>
              </>}
              <th style={{ ...right, color: "var(--success)" }}>Gross</th>
              {show("deductions") && <>
                <th style={right}>LOP</th>
                <th style={right}>PF (Ee)</th>
                <th style={right}>ESI (Ee)</th>
                <th style={right}>PT</th>
                <th style={right}>LWF (Ee)</th>
                <th style={right}>Other / adj.</th>
              </>}
              <th style={{ ...right, color: "var(--error)" }}>Deductions</th>
              <th style={{ ...right, color: "var(--success)" }}>Net pay</th>
              {show("employer") && <>
                <th style={right}>PF (Er)</th>
                <th style={right}>ESI (Er)</th>
                <th style={right}>LWF (Er)</th>
                <th style={right}>Employer total</th>
                <th style={right} title="Employee PF + Employer PF">Total PF</th>
              </>}
              {show("ctc") && <>
                <th style={right}>Monthly CTC</th>
                <th style={right}>Earned CTC</th>
                <th style={right} title="Performance Allowance held back from Net pay">PA withheld</th>
                <th style={right} title="Previously withheld Performance Allowance paid this month">PA released</th>
                <th style={right} title="Net pay − PA withheld + PA released">Final payable</th>
              </>}
              <th />
            </tr>
          </thead>
          <tbody>
            {paged.pageRows.map(p => {
              const open = expanded === p.id;
              const d = p.day_breakdown;
              const negative = num(p.net_pay) < 0;
              return (
                <Fragment key={p.id}>
                  <tr style={{ cursor: "pointer", background: negative ? "rgba(186,26,26,0.05)" : undefined }}
                    onClick={() => setExpanded(open ? null : p.id)}>
                    <td>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{p.employee_name}</div>
                      <div style={{ fontSize: 11, color: "var(--on-variant)" }}>
                        {p.employee_id_code}{p.department ? ` · ${p.department}` : ""}{p.branch ? ` · ${p.branch}` : ""}
                      </div>
                    </td>
                    <td style={right}>
                      <span style={{ fontWeight: 600 }}>{days(paidDays(p))}</span>
                      <span style={{ color: "var(--outline)" }}> / {days(monthDays(p))}</span>
                      {num(p.lop_days) > 0 && !show("days") && (
                        <div style={{ fontSize: 11, color: "var(--error)" }}>LOP {days(p.lop_days)}</div>
                      )}
                      {manualDays(p) && (
                        <div style={{ fontSize: 11, color: "var(--warning, #b7791f)" }} title="LOP entered in Payroll Days">Manual days</div>
                      )}
                    </td>
                    {show("days") && <>
                      <td style={right}>{days(monthDays(p))}</td>
                      <td style={right}>{days(d?.not_employed_days ?? 0)}</td>
                      <td style={right}>{days(d?.eligible_days ?? monthDays(p))}</td>
                      <td style={{ ...right, color: num(p.lop_days) > 0 ? "var(--error)" : undefined }}>{days(p.lop_days)}</td>
                    </>}
                    {show("salary") && <>
                      <td style={right}>{inr(p.basic)}</td>
                      <td style={right}>{inr(p.hra)}</td>
                      <td style={right}>{inr(p.special_allowance)}</td>
                      <td style={right}>{inr(otherEarnings(p))}</td>
                      <td style={right}>{inr(monthlyGross(p))}</td>
                      <td style={right}>{inr(earnedGross(p))}</td>
                      <td style={right}>{inr(additions(p))}</td>
                    </>}
                    <td style={{ ...right, fontWeight: 700, color: "var(--success)" }}>{inr(p.gross_earnings)}</td>
                    {show("deductions") && <>
                      <td style={right}>{inr(p.lop_deduction)}</td>
                      <td style={right}>{inr(p.pf_employee)}</td>
                      <td style={right}>{inr(p.esi_employee)}</td>
                      <td style={right}>{inr(p.pt_deduction)}</td>
                      <td style={right}>{inr(p.lwf_employee)}</td>
                      <td style={right}>{inr(otherDeductions(p))}</td>
                    </>}
                    <td style={{ ...right, fontWeight: 600, color: "var(--error)" }}>{inr(p.total_deductions)}</td>
                    <td style={{ ...right, fontWeight: 700, color: negative ? "var(--error)" : "var(--success)" }}>
                      {inr(p.net_pay)}
                      {negative && <div style={{ fontSize: 11 }}>Negative</div>}
                    </td>
                    {show("employer") && <>
                      <td style={right}>{inr(p.pf_employer)}</td>
                      <td style={right}>{inr(p.esi_employer)}</td>
                      <td style={right}>{inr(p.lwf_employer)}</td>
                      <td style={right}>{inr(employerTotal(p))}</td>
                      <td style={right}>{inr(totalPf(p))}</td>
                    </>}
                    {show("ctc") && <>
                      <td style={right}>{inr(p.monthly_ctc)}</td>
                      <td style={right}>{p.earned_ctc != null ? inr(p.earned_ctc) : "—"}</td>
                      <td style={{ ...right, color: num(p.pa_withheld) > 0 ? "var(--error)" : undefined }}>{inr(p.pa_withheld)}</td>
                      <td style={right}>{inr(p.pa_released)}</td>
                      <td style={{ ...right, fontWeight: 700 }}>{inr(amountPayable(p))}</td>
                    </>}
                    <td>
                      <i className={`ti ${open ? "ti-chevron-up" : "ti-chevron-down"}`} style={{ color: "var(--outline)" }} />
                    </td>
                  </tr>
                  {open && (
                    <tr style={{ background: "var(--bg-low)" }}>
                      <td colSpan={colCount} style={{ padding: 0 }}><PayslipReviewDetail p={p} /></td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
            {rows.length > 0 && (
              <tr style={{ background: "var(--bg-low)", fontWeight: 700 }}>
                <td>Total ({rows.length})</td>
                <td style={right}>{days(sum(paidDays))}</td>
                {show("days") && <>
                  <td style={right}>{days(sum(monthDays))}</td>
                  <td style={right}>{days(sum(p => num(p.day_breakdown?.not_employed_days)))}</td>
                  <td style={right}>{days(sum(p => num(p.day_breakdown?.eligible_days ?? monthDays(p))))}</td>
                  <td style={right}>{days(sum(p => num(p.lop_days)))}</td>
                </>}
                {show("salary") && <>
                  <td style={right}>{inr(sum(p => num(p.basic)))}</td>
                  <td style={right}>{inr(sum(p => num(p.hra)))}</td>
                  <td style={right}>{inr(sum(p => num(p.special_allowance)))}</td>
                  <td style={right}>{inr(sum(otherEarnings))}</td>
                  <td style={right}>{inr(sum(monthlyGross))}</td>
                  <td style={right}>{inr(sum(earnedGross))}</td>
                  <td style={right}>{inr(sum(additions))}</td>
                </>}
                <td style={{ ...right, color: "var(--success)" }}>{inr(sum(p => num(p.gross_earnings)))}</td>
                {show("deductions") && <>
                  <td style={right}>{inr(sum(p => num(p.lop_deduction)))}</td>
                  <td style={right}>{inr(sum(p => num(p.pf_employee)))}</td>
                  <td style={right}>{inr(sum(p => num(p.esi_employee)))}</td>
                  <td style={right}>{inr(sum(p => num(p.pt_deduction)))}</td>
                  <td style={right}>{inr(sum(p => num(p.lwf_employee)))}</td>
                  <td style={right}>{inr(sum(otherDeductions))}</td>
                </>}
                <td style={{ ...right, color: "var(--error)" }}>{inr(sum(p => num(p.total_deductions)))}</td>
                <td style={{ ...right, color: "var(--success)" }}>{inr(sum(p => num(p.net_pay)))}</td>
                {show("employer") && <>
                  <td style={right}>{inr(sum(p => num(p.pf_employer)))}</td>
                  <td style={right}>{inr(sum(p => num(p.esi_employer)))}</td>
                  <td style={right}>{inr(sum(p => num(p.lwf_employer)))}</td>
                  <td style={right}>{inr(sum(employerTotal))}</td>
                  <td style={right}>{inr(sum(totalPf))}</td>
                </>}
                {show("ctc") && <>
                  <td style={right}>{inr(sum(p => num(p.monthly_ctc)))}</td>
                  <td style={right}>{inr(sum(p => num(p.earned_ctc)))}</td>
                  <td style={right}>{inr(sum(p => num(p.pa_withheld)))}</td>
                  <td style={right}>{inr(sum(p => num(p.pa_released)))}</td>
                  <td style={right}>{inr(sum(amountPayable))}</td>
                </>}
                <td />
              </tr>
            )}
          </tbody>
        </table>
        <TablePager {...paged} />
        {rows.length === 0 && payslips.length > 0 && (
          <div style={{ padding: 24, textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>
            No employees match this filter.
          </div>
        )}
      </div>
    </>
  );
}
