"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import { useEmployees } from "@/hooks/useEmployees";
import Pagination from "@/components/shared/Pagination";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { Employee, EmployeeStatusFilter } from "./_data";
import { apiToEmployee, type ApiEmployee } from "./[id]/_apiMapping";
import EmployeeDirectoryHeader from "./_components/EmployeeDirectoryHeader";
import BulkAssignManagerModal from "./_components/BulkAssignManagerModal";
import BulkMoveOrgUnitModal from "@/components/orgMove/BulkMoveOrgUnitModal";
import EmployeeStatCards from "./_components/EmployeeStatCards";
import EmployeeToolbar from "./_components/EmployeeToolbar";
import JoiningDateAlert from "@/components/employees/JoiningDateAlert";
import EmployeeTable from "./_components/EmployeeTable";
import AiAssistPanel from "./_components/AiAssistPanel";
import HireEmployeeModal from "./_components/HireEmployeeModal";
import BulkImportModal from "./_components/EmployeeImportModal";
import EmployeeDrawer from "./_components/EmployeeDrawer";
import ExportEmployeesModal from "./_components/ExportEmployeesModal";
import AppraisalBanner from "./_components/AppraisalBanner";
import InternshipBanner from "./_components/InternshipBanner";

const STATUS_FILTERS: { value: "all" | EmployeeStatusFilter; label: string }[] = [
  { value: "all",            label: "All Statuses"   },
  { value: "active",         label: "Active"         },
  { value: "onboarding",     label: "Onboarding"     },
  { value: "onboarding_submitted", label: "Onboarding submitted or completed" },
  { value: "probation",      label: "Probation"      },
  { value: "notice_period",  label: "Notice Period"  },
  { value: "inactive",       label: "Exited"         },
  { value: "stage:pre_joining", label: "Pre-Joining" },
  { value: "stage:unknown",     label: "Joining date missing" },
  { value: "stage:terminated",  label: "Terminated" },
];

// useSearchParams (reads ?action=hire for the admin dashboard's "Hire an
// employee" quick-action deep link) requires a Suspense boundary around it
// for the production build — same convention as settings/audit/page.tsx.
export default function EmployeesPage() {
  return (
    <Suspense fallback={null}>
      <EmployeesPageInner />
    </Suspense>
  );
}

function EmployeesPageInner() {
  const t = useT();
  const router = useRouter();
  const searchParams = useSearchParams();
  const canCreate = usePermission("employees.create");
  const canEdit = usePermission("employees.edit");
  const canEditOnboarding = usePermission("onboarding.edit");
  const canExport = usePermission("employees.export");
  const { showToast } = useToast();

  const emp = useEmployees();

  const [showModal, setShowModal] = useState(false);
  const [resumeDraftId, setResumeDraftId] = useState<string | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [showExport, setShowExport] = useState(false);
  const [showAssignManagers, setShowAssignManagers] = useState(false);
  const [showMoveOrgUnit, setShowMoveOrgUnit] = useState(false);
  const [showAiAssist, setShowAiAssist] = useState(false);
  const [drawerEmployee, setDrawerEmployee] = useState<Employee | null>(null);

  function open(id: string) {
    const found = emp.employees.find(e => e.id === id);
    if (found) { setDrawerEmployee(found); return; }
    router.push(`/dashboard/employees/${id}`);
  }

  // Lets other pages (e.g. the admin dashboard's "Hire an employee" quick
  // action) deep-link straight into the real Hire wizard instead of just
  // landing on the directory — same pattern as the ESS shell's own
  // `?tab=` deep link. Only honored when the user can actually create an
  // employee, matching the gate the directory's own "Hire employee" button
  // already applies.
  useEffect(() => {
    if (canCreate && searchParams.get("action") === "hire") setShowModal(true);
  }, [canCreate, searchParams]);

  // Lets the header's global search deep-link straight into the full-record
  // drawer (?open=<id>) instead of landing on the bare directory list.
  useEffect(() => {
    const openId = searchParams.get("open");
    if (!openId) return;
    router.replace("/dashboard/employees");
    const found = emp.employees.find(e => e.id === openId);
    if (found) { setDrawerEmployee(found); return; }
    clientApi.get<{ data: ApiEmployee }>(API.employees.detail(openId))
      .then(({ data }) => setDrawerEmployee(apiToEmployee(data.data, [])))
      .catch(() => showToast(t("Could not load that employee."), "error"));
  }, [searchParams, router, emp.employees, showToast, t]);

  return (
    <div className="emp-fit">
      <EmployeeDirectoryHeader
        totalHeadcount={emp.total}
        canCreate={canCreate}
        canUseAiAssist={canEdit}
        canExport={canExport}
        onResumeDraft={id => setResumeDraftId(id)}
        onOpenAiAssist={() => setShowAiAssist(true)}
        onExport={() => setShowExport(true)}
        onHireEmployee={() => setShowModal(true)}
        canAssignManagers={canEdit}
        onAssignManagers={() => setShowAssignManagers(true)}
        onMoveOrgUnit={() => setShowMoveOrgUnit(true)}
      />

      {/* Section spacing comes from .emp-fit's gap (directory-theme.css) — the stats, banner and panel are
          direct children so the reference's compact `.page > .stats` / `.page > .panel` rules apply. */}
      <EmployeeStatCards stats={emp.stats} />

      <AppraisalBanner />
      <InternshipBanner onChanged={emp.refetchAll} />

      <section className="panel">
        <div className="panel-h">
          <h2>
            {t("All")} <em className="hl">{t("employees")}</em>
            <span className="cnt">
              {emp.search.trim()
                ? t("{count} matches for \"{query}\"", { count: emp.totalCount, query: emp.search.trim() })
                : t("{count} of {total}", { count: emp.totalCount, total: emp.total })}
            </span>
          </h2>
        </div>
        <JoiningDateAlert
          missingCount={emp.missingJoiningDates}
          onShow={() => emp.setStatus("stage:unknown")}
        />
        <EmployeeToolbar
          search={emp.search} onSearchChange={emp.setSearch} onSearchSubmit={emp.submitSearch} searching={emp.loading}
          branch={emp.branch} branchOptions={emp.branchOptions} onBranchChange={emp.setBranch}
          isAdmin={emp.isAdmin} userBranch={emp.userBranch}
          dept={emp.dept} deptOptions={emp.deptOptions} onDeptChange={emp.setDept}
          employmentType={emp.employmentType} onEmploymentTypeChange={emp.setEmploymentType}
          accountAccess={emp.accountAccess} onAccountAccessChange={emp.setAccountAccess}
          status={emp.status} statusFilters={STATUS_FILTERS} onStatusChange={emp.setStatus}
          hasActiveFilters={emp.hasActiveFilters} onClearFilters={emp.clearFilters}
          canImport={canCreate} onBulkImport={() => setShowImport(true)}
        />

        <EmployeeTable
          employees={emp.employees}
          loading={emp.loading}
          fetchError={emp.fetchError}
          canEditOnboarding={canEditOnboarding}
          canEdit={canEdit}
          togglingId={emp.toggling}
          onOpen={open}
          onToggleStatus={emp.toggleStatus}
          onRetry={() => emp.fetchEmployees()}
          onActionApplied={() => { emp.fetchEmployees(); emp.refreshStats(); }}
          hasActiveFilters={emp.hasActiveFilters} onClearFilters={emp.clearFilters}
        />

        <Pagination
          page={emp.page} totalPages={emp.totalPages} totalCount={emp.totalCount}
          pageSize={20} itemLabel={t("employees")} onPageChange={emp.handlePageChange}
        />
      </section>

      {(showModal || resumeDraftId) && (
        <HireEmployeeModal
          initialHireActionId={resumeDraftId ?? undefined}
          onClose={() => { setShowModal(false); setResumeDraftId(null); }}
          onHired={() => {
            emp.fetchEmployees(emp.search, 1);
            emp.refreshStats();
            // The wizard modal closes itself right after this fires (see
            // HireEmployeeModal's own onHired wrapper) — nothing told the
            // user the hire actually succeeded. QA: "after successful
            // hiring it was not showing successfully message".
            showToast(t("Employee hired successfully."), "success");
          }}
        />
      )}

      {showAiAssist && (
        <AiAssistPanel
          departments={emp.deptOptions}
          branches={emp.branchOptions}
          onClose={() => setShowAiAssist(false)}
          onApply={result => emp.applyFilters({ status: result.status, branch: result.branch, dept: result.department, search: result.search })}
        />
      )}

      {showAssignManagers && (
        <BulkAssignManagerModal onClose={() => setShowAssignManagers(false)} onDone={emp.refetchAll} />
      )}

      {showMoveOrgUnit && (
        <BulkMoveOrgUnitModal onClose={() => setShowMoveOrgUnit(false)} onDone={emp.refetchAll} />
      )}

      {showImport && (
        <BulkImportModal onClose={() => setShowImport(false)} onSuccess={() => { emp.fetchEmployees(emp.search, 1); emp.refreshStats(); }} />
      )}

      {showExport && <ExportEmployeesModal filters={emp.exportFilters} onClose={() => setShowExport(false)} />}

      {drawerEmployee && (
        <EmployeeDrawer employee={drawerEmployee} onClose={() => setDrawerEmployee(null)} onChanged={emp.refetchAll} />
      )}
    </div>
  );
}
