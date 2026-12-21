"use client";

// Organization > Admin Changed Employee Passwords: only the employees whose password an administrator has changed (Employees >
// Actions > Change Password), one row each, with who changed it last and when, and Change Password / View History. A password
// assigned in this tab, here or from Employees, can be shown and copied in its row until a refresh or sign-out. Open to the same people
// as Change Password (Employees: reset password AND edit); proxy.ts guards the route and the server checks every API call.

import { useState } from "react";
import ChangePasswordModal from "@/components/employees/ChangePasswordModal";
import Pagination from "@/components/shared/Pagination";
import { useToast } from "@/components/ToastProvider";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { PASSWORDS_PAGE_SIZE, usePasswordManagement } from "@/hooks/usePasswordManagement";
import type { AdminChangePasswordOutcome } from "@/types/accountAccess";
import type { EmployeePasswordRow } from "@/types/passwordManagement";
import PasswordChangeTable from "./_components/PasswordChangeTable";
import PasswordChangeToolbar from "./_components/PasswordChangeToolbar";
import PasswordHistoryModal from "./_components/PasswordHistoryModal";

export default function EmployeePasswordsPage() {
  const t = useT();
  const user = useCurrentUser();
  const canResetPasswords = usePermission("employees.reset_password");
  const canEditEmployees = usePermission("employees.edit");
  if (!user) return null;   // still reading who is signed in
  if (!canResetPasswords || !canEditEmployees) {
    return <div className="alert alert-error" role="alert">{t("You do not have permission to view employee passwords.")}</div>;
  }
  return <EmployeePasswords />;
}

function EmployeePasswords() {
  const t = useT();
  const { showToast } = useToast();
  const passwords = usePasswordManagement();
  const [changing, setChanging] = useState<EmployeePasswordRow | null>(null);
  const [historyOf, setHistoryOf] = useState<EmployeePasswordRow | null>(null);
  const page = passwords.list.data;

  function onChanged(outcome: AdminChangePasswordOutcome) {
    setChanging(null);
    showToast(t(outcome.message), "success");
    if (!outcome.emailSent) showToast(t("The email telling the employee could not be sent. Check Email Logs."), "error");
    passwords.showLatestChange();
  }

  return (
    <div className="pwd-page">
      <div className="pagehead"><h1>{t("Admin Changed Employee")} <em className="hl">{t("Passwords")}</em></h1></div>

      <section className="panel">
        <PasswordChangeToolbar filters={passwords.filters} choices={page} isSearching={passwords.list.loading}
          onChange={passwords.setFilter} hasActiveFilters={passwords.hasActiveFilters} onClear={passwords.clearFilters} />
        <PasswordChangeTable
          rows={page?.results ?? []} loading={passwords.list.loading} error={passwords.list.error} isFiltered={passwords.hasActiveFilters}
          onRetry={passwords.list.refetch} onChangePassword={setChanging} onShowHistory={setHistoryOf}
        />
        {page && (
          <Pagination page={page.page} totalPages={page.total_pages} totalCount={page.count} pageSize={PASSWORDS_PAGE_SIZE}
            itemLabel="employees" onPageChange={passwords.setPage} />
        )}
      </section>

      {changing && <ChangePasswordModal employeeUuid={changing.employee} isSimple onClose={() => setChanging(null)} onChanged={onChanged} />}
      {historyOf && <PasswordHistoryModal employee={historyOf} onClose={() => setHistoryOf(null)} />}
    </div>
  );
}
