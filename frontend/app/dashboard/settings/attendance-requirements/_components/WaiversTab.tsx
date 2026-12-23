"use client";

// Read-only history of waivers: the running ones by default, or all including ended and undone.
import { useState } from "react";
import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import { useRequirementWaivers } from "@/hooks/useRequirementWaivers";
import { formatDate } from "@/lib/formatDate";
import type { WaiverStatusFilter } from "@/types/attendanceRequirements";

const PAGE_SIZE = 20;

export default function WaiversTab() {
  const t = useT();
  const [pageNumber, setPageNumber] = useState(1);
  const [status, setStatus] = useState<WaiverStatusFilter>("active");
  const waivers = useRequirementWaivers(pageNumber, status);
  const rows = waivers.page?.results ?? [];
  const count = waivers.page?.count ?? 0;

  return (
    <div className="card">
      <div className="card-body">
        <div role="group" style={{ display: "flex", gap: 8, marginBottom: 12 }}>
          {(["active", "all"] as const).map(option => (
            <button key={option} type="button" className={`btn ${status === option ? "btn-filled" : "btn-ghost"}`} aria-pressed={status === option} onClick={() => { setStatus(option); setPageNumber(1); }}>
              {option === "active" ? t("Active only") : t("All")}
            </button>
          ))}
        </div>
        {waivers.error && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the list.")}</p>}
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead><tr><th>{t("Employee")}</th><th>{t("Requirement")}</th><th>{t("Reason")}</th><th>{t("Waived by")}</th><th>{t("Waived on")}</th><th>{t("Ends on")}</th><th>{t("Undone")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.id}>
                  <td>{row.fullName} <span style={{ color: "var(--on-variant)" }}>{row.employeeCode}</span></td>
                  <td>{row.label}</td>
                  <td>{row.reason}</td>
                  <td>{row.waivedBy}</td>
                  <td>{formatDate(row.createdAt)}</td>
                  <td>{formatDate(row.expiresOn)}</td>
                  <td>{row.revokedAt ? `${formatDate(row.revokedAt)} · ${row.revokedBy ?? ""} · ${row.revokeReason ?? ""}` : ""}</td>
                </tr>
              ))}
              {!waivers.loading && rows.length === 0 && <tr><td colSpan={7} style={{ textAlign: "center", color: "var(--on-variant)" }}>{t("Nobody has a waiver.")}</td></tr>}
            </tbody>
          </table>
        </div>
        <Pagination page={pageNumber} totalPages={Math.ceil(count / PAGE_SIZE)} totalCount={count} pageSize={PAGE_SIZE} itemLabel="waivers" onPageChange={setPageNumber} />
      </div>
    </div>
  );
}
