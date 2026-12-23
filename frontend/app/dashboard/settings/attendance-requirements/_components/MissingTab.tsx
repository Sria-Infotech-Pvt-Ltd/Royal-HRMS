"use client";

// Who is missing what: search, filter by requirement, and for each person the missing items (with a Waive button) and waived items (with Undo).
import { useState } from "react";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import Pagination from "@/components/shared/Pagination";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useT } from "@/hooks/useI18n";
import { useRequirementsReport } from "@/hooks/useRequirementsReport";
import type { RequirementReportRow, RequirementSetting } from "@/types/attendanceRequirements";
import RevokeWaiverModal from "./RevokeWaiverModal";
import WaiveModal from "./WaiveModal";

const PAGE_SIZE = 20;
interface MissingTabProps { requirements: RequirementSetting[]; canEdit: boolean }
interface WaiveTarget { row: RequirementReportRow; key: string }
interface RevokeTarget extends WaiveTarget { waiverId: string }

export default function MissingTab({ requirements, canEdit }: MissingTabProps) {
  const t = useT();
  const [search, setSearch] = useState("");
  const [key, setKey] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [target, setTarget] = useState<WaiveTarget | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<RevokeTarget | null>(null);
  const report = useRequirementsReport(pageNumber, useDebouncedValue(search.trim()), key);
  const rows = report.page?.results ?? [];
  const labelOf = (itemKey: string) => requirements.find(item => item.key === itemKey)?.label ?? itemKey;

  async function confirmWaive(reason: string, expiresOn: string) {
    if (!target) return;
    const isDone = await report.waive({ employeeId: target.row.employeeId, key: target.key, reason, expiresOn });
    if (isDone) setTarget(null);
  }

  async function confirmRevoke(reason: string) {
    if (!revokeTarget) return;
    const isDone = await report.undoWaiver(revokeTarget.waiverId, reason);
    if (isDone) setRevokeTarget(null);
  }

  return (
    <div className="card">
      <div className="card-body">
        <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", marginBottom: 14 }}>
          <div>
            <label className="field-label" htmlFor="requirements-search">{t("Search")}</label>
            <input id="requirements-search" className="field-input" type="search" value={search} placeholder={t("Search by name or employee code")} onChange={event => { setSearch(event.target.value); setPageNumber(1); }} />
          </div>
          <div>
            <label className="field-label" htmlFor="requirements-filter">{t("Requirement")}</label>
            <select id="requirements-filter" className="field-input" value={key} onChange={event => { setKey(event.target.value); setPageNumber(1); }}>
              <option value="">{t("All requirements")}</option>
              {requirements.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}
            </select>
          </div>
        </div>
        {report.error && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the list.")}</p>}
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead><tr><th>{t("Employee")}</th><th>{t("Code")}</th><th>{t("Missing")}</th><th>{t("Waived")}</th></tr></thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.employeeId}>
                  <td>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                      <HolderAvatar name={row.fullName} photoUrl={row.profilePhotoUrl} style={{ width: 28, height: 28, borderRadius: "50%", display: "inline-flex", alignItems: "center", justifyContent: "center", background: "var(--bg-low)", fontSize: 11, fontWeight: 700 }} />
                      {row.fullName}
                    </span>
                  </td>
                  <td>{row.employeeCode}</td>
                  <td>
                    <span style={{ display: "inline-flex", flexWrap: "wrap", gap: 6 }}>
                      {row.missing.map(itemKey => (
                        <span key={itemKey} style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "2px 4px 2px 10px", borderRadius: 99, fontSize: 12, background: "var(--error-c)", color: "var(--error)" }}>
                          {labelOf(itemKey)}
                          {canEdit && <button type="button" className="btn btn-ghost" style={{ padding: "1px 8px", fontSize: 11 }} onClick={() => setTarget({ row, key: itemKey })}>{t("Waive")}</button>}
                        </span>
                      ))}
                    </span>
                  </td>
                  <td>
                    <span style={{ display: "inline-flex", flexWrap: "wrap", gap: 6 }}>
                      {row.waived.map(itemKey => {
                        const waiverId = row.waivers?.find(waiver => waiver.key === itemKey)?.waiverId;
                        return (
                          <span key={itemKey} style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "2px 4px 2px 10px", borderRadius: 99, fontSize: 12, background: "var(--bg-low)" }}>
                            {labelOf(itemKey)}
                            {canEdit && waiverId && <button type="button" className="btn btn-ghost" style={{ padding: "1px 8px", fontSize: 11 }} disabled={report.isBusy} onClick={() => setRevokeTarget({ row, key: itemKey, waiverId })}>{t("Undo waiver")}</button>}
                          </span>
                        );
                      })}
                    </span>
                  </td>
                </tr>
              ))}
              {!report.loading && rows.length === 0 && <tr><td colSpan={4} style={{ textAlign: "center", color: "var(--on-variant)" }}>{t("Nobody is missing anything.")}</td></tr>}
            </tbody>
          </table>
        </div>
        <Pagination page={pageNumber} totalPages={Math.ceil((report.page?.count ?? 0) / PAGE_SIZE)} totalCount={report.page?.count ?? 0} pageSize={PAGE_SIZE} itemLabel="people" onPageChange={setPageNumber} />
      </div>
      {target && <WaiveModal personName={target.row.fullName} requirementLabel={labelOf(target.key)} isBusy={report.isBusy} onConfirm={(reason, expiresOn) => void confirmWaive(reason, expiresOn)} onClose={() => setTarget(null)} />}
      {revokeTarget && <RevokeWaiverModal personName={revokeTarget.row.fullName} requirementLabel={labelOf(revokeTarget.key)} isBusy={report.isBusy} onConfirm={reason => void confirmRevoke(reason)} onClose={() => setRevokeTarget(null)} />}
    </div>
  );
}
