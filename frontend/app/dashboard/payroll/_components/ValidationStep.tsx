"use client";

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { tr } from "@/lib/i18n/tr";
import { API } from "@/lib/api/endpoints";
import type { CycleCalculationIssues } from "@/types/payrollCtc";

// The checks run on the server over every payslip of the cycle (services_payroll_validation); dispatch applies the same
// ones. Errors block: they are fixed (then Recompute), never ignored here. Warnings may be marked reviewed.
interface Props { cycleId: string; isAttendanceBased?: boolean; onNext: () => void; onBack: () => void; }

type IssueSeverity = "error" | "warn";
type IssueStatus = "open" | "reviewed" | "ignored";

export interface ValidationItem {
  id: string;
  title: string;
  employees: string[];
  severity: IssueSeverity;
  message: string;
}

const SEV_CONFIG: Record<IssueSeverity, { icon: string; badge: string; label: string; border: string; iconColor: string }> = {
  error: { icon: "ti-alert-circle", badge: "badge badge-error", label: "Error", border: "var(--error)", iconColor: "var(--error)" },
  warn: { icon: "ti-alert-triangle", badge: "badge badge-warn", label: "Warning", border: "var(--warn)", iconColor: "var(--warn)" },
};

function titleOf(code: string): string {
  const titles: Record<string, string> = {
    outdated: tr("Outdated Calculation"), salary_starts_later: tr("Salary Starts Later"), previous_calculation: tr("Previous Payroll Calculation"),
    net_not_reconciled: tr("Net Pay Does Not Reconcile"), pf_split_not_reconciled: tr("PF Split Does Not Reconcile"),
    negative_net_pay: tr("Negative Net Pay"), ctc_over_allocated: tr("CTC Over-Allocated"),
    ctc_not_allocated: tr("CTC Not Fully Allocated"), negative_balancing: tr("Negative Balancing Component"),
    circular_formula: tr("Circular Formula"), negative_component: tr("Negative Component"),
    pf_newly_covered: tr("PF Newly Due"), no_statutory_config: tr("No Statutory Configuration"),
    esi_switched_off: tr("ESI Switched Off"), invalid_company_code_override: tr("Company Code Configuration Not Applied"),
  };
  return titles[code] ?? code.replace(/_/g, " ");
}

/** The server's report as the items this step lists: errors and warnings (information notes stay on the payslips). */
export function toValidationItems(report: CycleCalculationIssues | null): ValidationItem[] {
  if (!report) return [];
  if (report.payslip_count === 0) {
    return [{
      id: "no-payslips", title: tr("No Payslips Generated"), employees: [], severity: "error",
      message: tr("No payslips were generated. Go back to Earn & Deduct and compute salaries after every employee has a CTC."),
    }];
  }
  return report.issues
    .filter(issue => issue.severity === "error" || issue.severity === "warning")
    .map(issue => ({
      id: `${issue.severity}:${issue.code}`, title: titleOf(issue.code), employees: issue.employees ?? [],
      severity: issue.severity === "error" ? "error" : "warn", message: issue.message,
    }));
}

export default function ValidationStep({ cycleId, onNext, onBack }: Props) {
  const t = useT();
  const [statuses, setStatuses] = useState<Record<string, IssueStatus>>({});
  const { data: report, loading, error, refetch } = useFetch<CycleCalculationIssues>(API.payroll.cycleCalculationIssues(cycleId));

  const items = toValidationItems(report);
  const statusOf = (item: ValidationItem): IssueStatus => (item.severity === "error" ? "open" : statuses[item.id] ?? "open");
  const errors = items.filter(item => item.severity === "error").length;
  const openWarnings = items.filter(item => item.severity === "warn" && statusOf(item) === "open").length;
  const canContinue = !loading && !error && report !== null && errors === 0;

  return (
    <div className="card">
      <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
        <div className="card-title"><i className="ti ti-shield-check" /> {t("Validation")}</div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {loading && <span className="badge badge-neutral"><i className="ti ti-loader-2 animate-spin" /> {t("Checking…")}</span>}
          {!loading && errors > 0 && <span className="badge badge-error"><i className="ti ti-alert-circle" /> {errors === 1 ? t("{count} Error", { count: errors }) : t("{count} Errors", { count: errors })}</span>}
          {!loading && openWarnings > 0 && <span className="badge badge-warn"><i className="ti ti-alert-triangle" /> {openWarnings === 1 ? t("{count} Warning", { count: openWarnings }) : t("{count} Warnings", { count: openWarnings })}</span>}
          {!loading && report && errors === 0 && openWarnings === 0 && <span className="badge badge-success"><i className="ti ti-check" /> {t("All Clear")}</span>}
          <button type="button" className="btn btn-outline btn-sm" onClick={refetch} disabled={loading}><i className="ti ti-refresh" /> {t("Check again")}</button>
        </div>
      </div>

      <div className="card-body">
        {error && <div className="alert alert-error" role="alert" style={{ marginBottom: 20 }}><i className="ti ti-alert-circle" /><span>{error}</span></div>}
        {loading && !report ? (
          <div style={{ padding: "40px", textAlign: "center", color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 32, display: "block", marginBottom: 12 }} />
            {t("Running validation checks…")}
          </div>
        ) : report && (
          <>
            {errors > 0 && (
              <div className="alert alert-error" role="alert" style={{ marginBottom: 20 }}>
                <i className="ti ti-alert-circle" />
                <span><strong>{t("{count} critical error(s)", { count: errors })}</strong> {t("must be fixed before payslips are generated or paid. Fix the cause, then Recompute on the Earn & Deduct step.")}</span>
              </div>
            )}
            {errors === 0 && openWarnings > 0 && (
              <div className="alert alert-warn" style={{ marginBottom: 20 }}>
                <i className="ti ti-alert-triangle" />
                <span>{t("No critical errors. You may continue with {count} unresolved warning(s).", { count: openWarnings })}</span>
              </div>
            )}
            {items.length === 0 && (
              <div className="alert alert-success" style={{ marginBottom: 20 }}>
                <i className="ti ti-circle-check" />
                <span>{t("No issues detected. All {count} payslips look correct.", { count: report.payslip_count })}</span>
              </div>
            )}
            <ul style={{ display: "flex", flexDirection: "column", gap: 12, listStyle: "none", padding: 0, margin: 0 }}>
              {items.map(item => {
                const cfg = SEV_CONFIG[item.severity];
                const status = statusOf(item);
                const isDone = status !== "open";
                return (
                  <li key={item.id} style={{
                    border: `1.5px solid ${isDone ? "var(--outline-v)" : cfg.border}`, borderRadius: "var(--radius)",
                    padding: "14px 16px", background: isDone ? "var(--bg-low)" : "transparent", opacity: isDone ? 0.7 : 1,
                    display: "flex", alignItems: "flex-start", gap: 14, flexWrap: "wrap",
                  }}>
                    <i className={`ti ${cfg.icon}`} aria-hidden style={{ fontSize: 20, color: isDone ? "var(--outline)" : cfg.iconColor, marginTop: 1, flexShrink: 0 }} />
                    <div style={{ flex: 1, minWidth: 220 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4, flexWrap: "wrap" }}>
                        <span style={{ fontWeight: 600, fontSize: 13 }}>{item.title}</span>
                        <span className={cfg.badge}>{t(cfg.label)}</span>
                        {isDone && <span className={`badge ${status === "reviewed" ? "badge-success" : "badge-neutral"}`}>{status === "reviewed" ? t("Reviewed") : t("Ignored")}</span>}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 8 }}>{item.message}</div>
                      {item.employees.length > 0 && (
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                          {item.employees.map((name, i) => <span key={`${i}-${name}`} className="badge badge-neutral">{name}</span>)}
                        </div>
                      )}
                    </div>
                    {item.severity === "warn" && !isDone && (
                      <div style={{ display: "flex", gap: 8, flexShrink: 0 }}>
                        <button className="btn btn-success btn-sm" onClick={() => setStatuses(p => ({ ...p, [item.id]: "reviewed" }))}><i className="ti ti-check" /> {t("Reviewed")}</button>
                        <button className="btn btn-ghost btn-sm" onClick={() => setStatuses(p => ({ ...p, [item.id]: "ignored" }))}><i className="ti ti-eye-off" /> {t("Ignore")}</button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>

      <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "flex-end", gap: 10 }}>
        <button className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        <button className="btn btn-filled" onClick={onNext} disabled={!canContinue}>{t("Continue")} <i className="ti ti-arrow-right" /></button>
      </div>
    </div>
  );
}
