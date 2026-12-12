"use client";

import { useState, useEffect, useRef } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { isAttendanceBasedRun } from "@/lib/payrollMethod";
import type { PayrollCycle, PayrollEmployeeSelection, PayrollSettings } from "@/types/payroll";
import { cyclePeriodLabel } from "./payrollDashboardShared";
import PayrollPeriodStep      from "./PayrollPeriodStep";
import PayrollReadyStep       from "./PayrollReadyStep";
import PayrollEmployeesStep   from "./PayrollEmployeesStep";
import EarningsDeductionsStep from "./EarningsDeductionsStep";
import ReimbBonusesStep       from "./ReimbBonusesStep";
import CalculationStep        from "./CalculationStep";
import ValidationStep         from "./ValidationStep";
import CommitteeApprovalStep  from "./CommitteeApprovalStep";
import PayslipsStep           from "./PayslipsStep";
import BankTransferStep       from "./BankTransferStep";

// Maps a cycle's backend status to the wizard step key to resume at.
// attendance_approved (ready to calculate: pay does not depend on attendance, so every new run starts there) opens at the
// employee list, to choose who is calculated.
// payslips_generated opens at earnings (not validation) so the user can
// review existing payslips and optionally recompute to include new employees.
const STATUS_STEP_KEY: Record<string, string> = {
  draft:               "approval",
  attendance_pending:  "approval",
  attendance_approved: "employees",
  processing:          "calc",
  payslips_generated:  "earnings",
  query_window_open:   "payslips",
  paid:                "paid",
};

interface LockedBranch { id: string; name: string; }

interface Props {
  onCancel: () => void;
  initialCycleId?: string;
  initialStatus?: string;
  initialMonth?: string;
  initialYear?: string;
  /** Set when HR user opens wizard — pre-fills and locks the branch field. */
  lockedBranch?: LockedBranch;
  /** Set when admin opens wizard for a specific branch. */
  initialBranchId?: string;
  /** True when the opening user is a system admin. */
  isAdmin?: boolean;
}

interface StepDef { key: string; label: string; icon: string; }

export default function RunPayrollWizard({
  onCancel,
  initialCycleId,
  initialStatus,
  initialMonth,
  initialYear,
  lockedBranch,
  initialBranchId,
  isAdmin,
}: Props) {
  const t = useT();
  const { data: settings } = useFetch<PayrollSettings>(API.payroll.settings);
  const [step,    setStep]    = useState(0);
  // The furthest step reached, by key (indices shift when settings add the optional steps). Any step up to it can be
  // opened again from the progress bar; a step beyond it only through its predecessor's Continue, which does its work.
  const [furthestKey, setFurthestKey] = useState("period");
  const [cycleId, setCycleId] = useState<string | null>(initialCycleId ?? null);
  // Chosen on the Employees step, used by Earn. & Deduct.'s first calculation. null until the employee list loads.
  const [employeeSelection, setEmployeeSelection] = useState<PayrollEmployeeSelection | null>(null);
  const { data: cycle, refetch: refetchCycle } = useFetch<PayrollCycle>(cycleId ? API.payroll.cycle(cycleId) : null);
  // Only a historical run calculated with attendance still shows (and validates) loss of pay; a new run has none.
  const isAttendanceBased = isAttendanceBasedRun(cycle);
  const jumped = useRef(false);

  const showReimb = !!(settings?.enable_reimbursements || settings?.enable_bonuses);
  // Payroll committee (L1) review of the calculated pay, before payslips go out (Settings > Payroll Configuration).
  const showCommittee = settings?.committee_approval_enabled === true;

  const STEPS: StepDef[] = [
    { key: "period",     label: "Period Setup",    icon: "ti-calendar"      },
    { key: "approval",   label: "Approval",        icon: "ti-user-check"    },
    { key: "employees",  label: "Employees",       icon: "ti-users"         },
    { key: "earnings",   label: "Earn. & Deduct.", icon: "ti-cash"          },
    ...(showReimb ? [{ key: "reimb", label: "Reimb. & Bonuses", icon: "ti-gift" }] : []),
    { key: "calc",       label: "Calculation",     icon: "ti-calculator"    },
    { key: "validation", label: "Validation",      icon: "ti-shield-check"  },
    ...(showCommittee ? [{ key: "committee", label: "Committee", icon: "ti-users-group" }] : []),
    { key: "payslips",   label: "Payslips",        icon: "ti-file-invoice"  },
    { key: "paid",       label: "Mark as Paid",    icon: "ti-circle-check"  },
  ];

  // Once settings load, jump to the correct step for a resumed cycle.
  useEffect(() => {
    if (jumped.current || !initialStatus || !settings) return;
    const targetKey = STATUS_STEP_KEY[initialStatus];
    if (!targetKey) return;
    const idx = STEPS.findIndex(s => s.key === targetKey);
    if (idx >= 0) {
      setStep(idx);
      setFurthestKey(targetKey);
    }
    jumped.current = true;
  // eslint-disable-next-line react-hooks/exhaustive-deps -- STEPS is derived from settings, already in deps
  }, [settings]);

  const currentKey = STEPS[step]?.key ?? "";
  const furthest = Math.max(step, STEPS.findIndex(s => s.key === furthestKey));

  function goTo(idx: number) {
    const target = Math.min(Math.max(idx, 0), STEPS.length - 1);
    setStep(target);
    if (target > furthest) setFurthestKey(STEPS[target].key);
  }
  const next = () => goTo(step + 1);
  const back = () => goTo(step - 1);

  // A new run is ready to calculate at once (no approval before calculation), so the wizard passes the Approval stage and
  // opens the employee list; Approval stays reachable from the progress bar.
  function handleCycleCreated(id: string) {
    setCycleId(id);
    goTo(STEPS.findIndex(s => s.key === "employees"));
  }

  return (
    <div>
      {/* Step progress bar */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div style={{ padding: "16px 20px" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
            <span style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 10, fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>
              {t("Step {current} of {total} — {label}", { current: step + 1, total: STEPS.length, label: t(STEPS[step]?.label ?? "") })}
              {cycle && (
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 600, color: "var(--primary)", background: "var(--primary-c)", borderRadius: 99, padding: "3px 10px" }}>
                  <i className="ti ti-calendar" aria-hidden="true" />{cyclePeriodLabel(cycle)}
                  <span aria-hidden="true">·</span>
                  <i className="ti ti-building" aria-hidden="true" />{cycle.branch_name ?? t("All branches")}
                </span>
              )}
            </span>
            <button className="btn btn-ghost btn-sm" onClick={onCancel}>
              <i className="ti ti-x" /> {t("Cancel")}
            </button>
          </div>

          <div style={{ display: "flex", alignItems: "center", marginTop: 14, overflowX: "auto", paddingBottom: 4 }}>
            {STEPS.map((s, idx) => {
              const isCurrent = idx === step;
              const isDone = idx < furthest && !isCurrent;   // passed with Continue: open it again any time
              const isReachable = idx <= furthest;
              return (
              <div key={s.key} style={{ display: "flex", alignItems: "center", flex: idx < STEPS.length - 1 ? 1 : "none", minWidth: 0 }}>
                <button
                  type="button"
                  aria-disabled={!isReachable}
                  aria-current={isCurrent ? "step" : undefined}
                  title={isReachable ? undefined : t("Complete the earlier steps first.")}
                  style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 5, background: "none", border: "none", padding: 0, cursor: isReachable && !isCurrent ? "pointer" : "default" }}
                  onClick={() => isReachable && setStep(idx)}
                >
                  <div style={{
                    width: 34, height: 34, borderRadius: "50%",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    fontSize: 13, fontWeight: 600, flexShrink: 0,
                    background: isCurrent ? "var(--primary)" : isDone ? "var(--success)" : "var(--bg-high)",
                    color: isCurrent || isDone ? "#fff" : isReachable ? "var(--primary)" : "var(--on-variant)",
                    // Reached but not finished yet (the person went back from it): outlined, still clickable.
                    border: isReachable && !isCurrent && !isDone ? "2px solid var(--primary)" : "none",
                    boxShadow: isCurrent ? "0 0 0 3px color-mix(in srgb, var(--brand) 20%, transparent)" : "none",
                    transition: "all 0.2s",
                  }}>
                    {isDone
                      ? <i className="ti ti-check" style={{ fontSize: 14 }} />
                      : <i className={`ti ${s.icon}`} style={{ fontSize: 13 }} />}
                  </div>
                  <span style={{
                    fontSize: 10, whiteSpace: "nowrap", fontWeight: isCurrent ? 600 : 400,
                    color: isCurrent || (isReachable && !isDone) ? "var(--primary)" : isDone ? "var(--success)" : "var(--outline)",
                  }}>
                    {t(s.label)}
                  </span>
                </button>
                {idx < STEPS.length - 1 && (
                  <div style={{
                    flex: 1, height: 2, marginBottom: 18, marginLeft: 6, marginRight: 6,
                    background: idx < furthest ? "var(--success)" : "var(--bg-high)",
                    borderRadius: 99, transition: "background 0.3s",
                  }} />
                )}
              </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Step content */}
      {currentKey === "period" && (
        <PayrollPeriodStep
          settings={settings}
          onNext={handleCycleCreated}
          onBack={onCancel}
          initialMonth={initialMonth}
          initialYear={initialYear}
          lockedBranch={lockedBranch}
          initialBranchId={initialBranchId}
          isAdmin={isAdmin}
        />
      )}
      {currentKey === "approval" && cycleId && (
        <PayrollReadyStep onNext={next} onBack={back} />
      )}
      {currentKey === "employees" && cycleId && (
        <PayrollEmployeesStep
          cycleId={cycleId}
          selection={employeeSelection}
          onSelectionChange={setEmployeeSelection}
          onNext={next}
          onBack={back}
        />
      )}
      {currentKey === "earnings" && cycleId && (
        <EarningsDeductionsStep
          cycleId={cycleId}
          selection={employeeSelection}
          isAttendanceBased={isAttendanceBased}
          onCalculated={refetchCycle}
          onNext={next}
          onBack={back}
        />
      )}
      {currentKey === "reimb" && cycleId && settings && (
        <ReimbBonusesStep
          cycleId={cycleId}
          enableReimbursements={settings.enable_reimbursements}
          enableBonuses={settings.enable_bonuses}
          onNext={next}
          onBack={back}
        />
      )}
      {currentKey === "calc" && cycleId && (
        <CalculationStep cycleId={cycleId} onNext={next} onBack={back} />
      )}
      {currentKey === "validation" && cycleId && (
        <ValidationStep cycleId={cycleId} isAttendanceBased={isAttendanceBased} onNext={next} onBack={back} />
      )}
      {currentKey === "committee" && cycleId && (
        <CommitteeApprovalStep cycleId={cycleId} onNext={next} onBack={back} />
      )}
      {currentKey === "payslips" && cycleId && (
        <PayslipsStep cycleId={cycleId} onNext={next} onBack={back} />
      )}
      {currentKey === "paid" && cycleId && (
        <BankTransferStep cycleId={cycleId} onNext={onCancel} onBack={back} />
      )}
    </div>
  );
}
