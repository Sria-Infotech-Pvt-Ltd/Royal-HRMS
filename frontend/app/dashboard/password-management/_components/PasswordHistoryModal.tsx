"use client";

// View History: every administrator password change of one employee, newest first: who made it, when, and whether it is the
// latest one or an earlier one. Never a password: the server keeps none.

import RefModal from "@/components/employees/RefModal";
import StatusPill from "@/components/employees/StatusPill";
import LoadingState from "@/components/LoadingState";
import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import { PASSWORDS_PAGE_SIZE } from "@/hooks/usePasswordManagement";
import { usePasswordHistory } from "@/hooks/usePasswordHistory";
import { formatDateTime } from "@/lib/formatDate";
import type { EmployeePasswordRow } from "@/types/passwordManagement";

interface Props {
  employee: EmployeePasswordRow;
  onClose: () => void;
}

export default function PasswordHistoryModal({ employee, onClose }: Props) {
  const t = useT();
  const { history, page, setPage } = usePasswordHistory(employee.employee);
  const data = history.data;

  return (
    <RefModal title={t("Password change")} accent={t("history")} subtitle={`${employee.employee_name} · ${employee.employee_code}`}
      maxWidth={560} onClose={onClose} actions={<button className="rvbtn pri" type="button" onClick={onClose}>{t("Close")}</button>}>
      {history.loading && !data && <LoadingState />}
      {history.error && <div className="alert alert-error" role="alert">{t(history.error)}</div>}
      {data && (
        <table>
          <thead>
            <tr><th>{t("Changed By")}</th><th>{t("Changed on")}</th><th>{t("Status")}</th></tr>
          </thead>
          <tbody>
            {data.results.map(change => (
              <tr key={change.id}>
                <td>{change.changed_by_name || "—"}</td>
                <td>{formatDateTime(change.changed_at)}</td>
                <td><StatusPill label={change.is_latest ? t("Latest change") : t("Previous change")} tone={change.is_latest ? "success" : "neutral"} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {data && data.total_pages > 1 && (
        <Pagination page={page} totalPages={data.total_pages} totalCount={data.count} pageSize={PASSWORDS_PAGE_SIZE}
          itemLabel="password changes" onPageChange={setPage} />
      )}
    </RefModal>
  );
}
