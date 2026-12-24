"use client";

// Read-only: punches people tried while attendance was paused for them. Nothing was recorded for these.
import { useState } from "react";
import Pagination from "@/components/shared/Pagination";
import { useBlockedAttempts } from "@/hooks/useBlockedAttempts";
import { useT } from "@/hooks/useI18n";
import type { RequirementSetting } from "@/types/attendanceRequirements";

const PAGE_SIZE = 20;
interface BlockedAttemptsTabProps { requirements: RequirementSetting[] }

export default function BlockedAttemptsTab({ requirements }: BlockedAttemptsTabProps) {
  const t = useT();
  const [pageNumber, setPageNumber] = useState(1);
  const attempts = useBlockedAttempts(pageNumber);
  const rows = attempts.page?.results ?? [];
  const labelOf = (itemKey: string) => requirements.find(item => item.key === itemKey)?.label ?? itemKey;

  return (
    <div className="card">
      <div className="card-body">
        <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "var(--on-variant)" }}>
          <i className="ti ti-info-circle" aria-hidden="true" /> {t("These are punches people tried while attendance was paused for them. To add the time back, use the Corrections tab in Attendance.")}
        </p>
        {attempts.error && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the list.")}</p>}
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead><tr><th>{t("Employee")}</th><th>{t("Code")}</th><th>{t("Tried at")}</th><th>{t("Punch")}</th><th>{t("Source")}</th><th>{t("Missing")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id}>
                  <td>{row.fullName}</td>
                  <td>{row.employeeCode}</td>
                  <td>{new Date(row.attemptedAt).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
                  <td>{row.punchType}</td>
                  <td>{row.source}</td>
                  <td>{row.missing.map(labelOf).join(", ")}</td>
                </tr>
              ))}
              {!attempts.loading && rows.length === 0 && <tr><td colSpan={6} style={{ textAlign: "center", color: "var(--on-variant)" }}>{t("Nobody has tried to mark attendance while blocked.")}</td></tr>}
            </tbody>
          </table>
        </div>
        <Pagination page={pageNumber} totalPages={Math.ceil((attempts.page?.count ?? 0) / PAGE_SIZE)} totalCount={attempts.page?.count ?? 0} pageSize={PAGE_SIZE} itemLabel="attempts" onPageChange={setPageNumber} />
      </div>
    </div>
  );
}
