"use client";

import { useState } from "react";
import { usePermission } from "@/hooks/usePermission";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { PayrollScope } from "@/types/payroll";
import PayrollDashboard   from "./_components/PayrollDashboard";
import RunPayrollWizard   from "./_components/RunPayrollWizard";
import BranchStatusOverview from "./_components/BranchStatusOverview";
import PayrollReports     from "./_components/PayrollReports";
import PayrollAnalytics   from "./_components/PayrollAnalytics";
import SalarySetupTab     from "./_components/SalarySetupTab";
import PayrollAdjustments from "./_components/PayrollAdjustments";
import PayslipQueriesTab  from "./_components/PayslipQueriesTab";

type TabId = "dashboard" | "salary_setup" | "adjustments" | "queries" | "reports" | "analytics";

const TABS: { id: TabId; label: string; icon: string }[] = [
  { id: "dashboard",    label: "Dashboard",    icon: "ti-layout-dashboard" },
  { id: "salary_setup", label: "Salary Setup", icon: "ti-currency-rupee"   },
  { id: "adjustments",  label: "Adjustments",  icon: "ti-adjustments-alt"  },
  { id: "queries",      label: "Payslip Queries", icon: "ti-message-circle" },
  { id: "reports",      label: "Reports",      icon: "ti-report"            },
  { id: "analytics",    label: "Analytics",    icon: "ti-chart-bar"         },
];

interface ResumeState { cycleId: string; status: string; cycleStart?: string; }
interface BranchWizardState { branchId?: string; branchName?: string; }

export default function PayrollPage() {
  const canCreate = usePermission("payroll.create");
  const user      = useCurrentUser();

  const canView   = usePermission("payroll.view");
  const isAdmin = user?.is_superuser === true;
  const userBranch = user?.branch ?? "";
  // Branches this user may run payroll for (own branch unless an administrator widened it).
  const { data: scope } = useFetch<PayrollScope>(canView ? API.payroll.myAccessScope : null);
  const multiBranch = isAdmin || (scope?.branches.length ?? 0) > 1;

  const [active,    setActive]    = useState<TabId>("dashboard");
  const [runWizard, setRunWizard] = useState(false);
  const [resume,    setResume]    = useState<ResumeState | null>(null);
  // Salary month(s) of the branches' current cycles (from Branch Payroll Status), for the heading.
  const [periods,   setPeriods]   = useState("");
  const [branchWizard, setBranchWizard] = useState<BranchWizardState>({});
  const [pendingPeriod, setPendingPeriod] = useState<{ month?: string; year?: string }>({});

  /** Admin opens wizard for a specific branch. */
  function openForBranch(branchId: string, branchName: string) {
    setResume(null);
    setBranchWizard({ branchId, branchName });
    setPendingPeriod({});
    setRunWizard(true);
  }

  /** HR opens wizard for their own branch. month/year are set when opened
   * from the payroll calendar's "Run {month} Payroll" button. */
  function openFresh(month?: string, year?: string) {
    setResume(null);
    setBranchWizard({});
    setPendingPeriod({ month, year });
    setRunWizard(true);
  }

  function openResume(cycleId: string, status: string, cycleStart?: string) {
    setResume({ cycleId, status, cycleStart });
    setBranchWizard({});
    setPendingPeriod({});
    setRunWizard(true);
  }

  function closeWizard() {
    setResume(null);
    setBranchWizard({});
    setPendingPeriod({});
    setRunWizard(false);
  }

  // Build wizard props depending on role
  const wizardProps = multiBranch
    ? {
        isAdmin: true as const,
        branchOptions: scope?.branches,
        initialBranchId: branchWizard.branchId,
        initialMonth: pendingPeriod.month,
        initialYear: pendingPeriod.year,
      }
    : {
        lockedBranch: userBranch
          ? { id: "", name: userBranch }  // id resolved server-side via user.branch
          : undefined,
        initialMonth: pendingPeriod.month,
        initialYear: pendingPeriod.year,
      };

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">Payroll Management</div>
          <div className="page-sub">
            Process, approve and disburse salaries
            {runWizard && resume?.cycleStart
              ? ` — ${new Date(resume.cycleStart).toLocaleString("en-IN", { month: "long", year: "numeric" })}`
              : periods ? ` — Current payroll period${periods.includes(",") ? "s" : ""}: ${periods}` : ""}
            {!multiBranch && userBranch && (
              <span style={{ marginLeft: 10, fontSize: 12, color: "var(--primary)", fontWeight: 600 }}>
                <i className="ti ti-building" style={{ marginRight: 4 }} />{userBranch}
              </span>
            )}
          </div>
        </div>
        {!runWizard && (
          <div className="page-actions">
            {canCreate && (
              <button className="btn btn-filled btn-sm" onClick={() => openFresh()}>
                <i className="ti ti-player-play" />
                {multiBranch ? "Run Payroll" : `Run Payroll — ${userBranch}`}
              </button>
            )}
          </div>
        )}
      </div>

      {/* HR: no branch assigned warning */}
      {!isAdmin && !userBranch && !runWizard && (
        <div className="alert alert-warn" style={{ marginBottom: 20 }}>
          <i className="ti ti-alert-triangle" />
          <span>
            Your account is not assigned to a branch. Payroll actions are unavailable until an
            administrator assigns you to a branch in Settings → Employees.
          </span>
        </div>
      )}

      {runWizard ? (
        <RunPayrollWizard
          onCancel={closeWizard}
          initialCycleId={resume?.cycleId}
          initialStatus={resume?.status}
          {...wizardProps}
        />
      ) : (
        <>
          <div className="tabs">
            {TABS.map(tab => (
              <button
                key={tab.id}
                className={`tab${active === tab.id ? " active" : ""}`}
                onClick={() => setActive(tab.id)}
              >
                <i className={`ti ${tab.icon}`} style={{ marginRight: 5 }} />{tab.label}
              </button>
            ))}
          </div>

          {active === "dashboard" && (
            <>
              {/* Admin sees every branch; branch-scoped users (branch_admin, HR) see only
                  their own branch — the backend scopes the response accordingly. */}
              {(multiBranch || userBranch) && (
                <BranchStatusOverview
                  onRunBranch={openForBranch}
                  onResumeBranch={openResume}
                  onPeriods={setPeriods}
                />
              )}
              <PayrollDashboard
                onRunPayroll={openFresh}
                onResumeCycle={openResume}
                canResume={canCreate}
              />
            </>
          )}
          {active === "salary_setup" && <SalarySetupTab />}
          {active === "adjustments"  && <PayrollAdjustments />}
          {active === "queries"      && <PayslipQueriesTab />}
          {active === "reports"      && <PayrollReports />}
          {active === "analytics"    && <PayrollAnalytics />}
        </>
      )}
    </div>
  );
}
