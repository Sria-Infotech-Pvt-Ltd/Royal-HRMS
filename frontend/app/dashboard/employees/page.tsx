"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import { useEmployees } from "@/hooks/useEmployees";
import { useDirectoryLayout } from "@/hooks/useDirectoryLayout";
import { useDirectoryViews } from "@/hooks/useDirectoryViews";
import { toolbarFilters } from "@/lib/employeeDirectoryToolbar";
import type { AssistReading } from "@/lib/employeeAssist";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { Employee } from "./_data";
import { apiToEmployee, type ApiEmployee } from "./[id]/_apiMapping";
import EmployeeDirectoryHeader from "./_components/EmployeeDirectoryHeader";
import BulkAssignManagerModal from "./_components/BulkAssignManagerModal";
import EmployeeStatCards from "./_components/EmployeeStatCards";
import EmployeeDirectoryPanel from "./_components/EmployeeDirectoryPanel";
import AiAssistPanel from "./_components/AiAssistPanel";
import HireEmployeeModal from "./_components/HireEmployeeModal";
import BulkImportModal from "./_components/EmployeeImportModal";
import EmployeeDrawer from "./_components/EmployeeDrawer";
import ExportEmployeesModal from "./_components/ExportEmployeesModal";
import AppraisalBanner from "./_components/AppraisalBanner";
import InternshipBanner from "./_components/InternshipBanner";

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

  const layout = useDirectoryLayout();
  const emp = useEmployees(layout);
  const views = useDirectoryViews({ layout, toolbar: emp.toolbar, onApplyToolbar: toolbar => emp.applyToolbar(toolbarFilters(toolbar)) });

  const [showModal, setShowModal] = useState(false);
  const [resumeDraftId, setResumeDraftId] = useState<string | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [showExport, setShowExport] = useState(false);
  const [showAssignManagers, setShowAssignManagers] = useState(false);
  const [showAiAssist, setShowAiAssist] = useState(false);
  const [drawerEmployee, setDrawerEmployee] = useState<Employee | null>(null);

  /** AI Assist's answer replaces every filter; the columns and the order stay. */
  function applyAssist({ toolbar, search, filters }: AssistReading) {
    layout.apply({ columns: layout.columns, filters, sort: layout.sort });
    emp.applyToolbar(toolbar, search);
  }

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
        onBulkImport={() => setShowImport(true)}
        onHireEmployee={() => setShowModal(true)}
        canAssignManagers={canEdit}
        onAssignManagers={() => setShowAssignManagers(true)}
      />

      {/* Section spacing comes from .emp-fit's gap (directory-theme.css) — the stats, banner and panel are
          direct children so the reference's compact `.page > .stats` / `.page > .panel` rules apply. */}
      <EmployeeStatCards stats={emp.stats} />

      <AppraisalBanner />
      <InternshipBanner onChanged={emp.refetchAll} />

      <EmployeeDirectoryPanel
        list={emp} layout={layout} views={views} canEdit={canEdit} canEditOnboarding={canEditOnboarding} onOpen={open}
      />

      {(showModal || resumeDraftId) && (
        <HireEmployeeModal
          initialHireActionId={resumeDraftId ?? undefined}
          onClose={() => { setShowModal(false); setResumeDraftId(null); }}
          onHired={() => {
            emp.fetchEmployees();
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
          fields={layout.fields}
          onClose={() => setShowAiAssist(false)}
          onApply={applyAssist}
        />
      )}

      {showAssignManagers && (
        <BulkAssignManagerModal onClose={() => setShowAssignManagers(false)} onDone={emp.refetchAll} />
      )}

      {showImport && (
        <BulkImportModal onClose={() => setShowImport(false)} onSuccess={() => { emp.fetchEmployees(); emp.refreshStats(); }} />
      )}

      {showExport && (
        <ExportEmployeesModal
          columns={layout.columns} employeeCount={emp.totalCount}
          request={{ toolbar: emp.toolbar, filters: layout.filters, sort: layout.sort }} onClose={() => setShowExport(false)}
        />
      )}

      {drawerEmployee && (
        <EmployeeDrawer key={drawerEmployee.id} employee={drawerEmployee} onClose={() => setDrawerEmployee(null)} onChanged={emp.refetchAll} />
      )}
    </div>
  );
}
