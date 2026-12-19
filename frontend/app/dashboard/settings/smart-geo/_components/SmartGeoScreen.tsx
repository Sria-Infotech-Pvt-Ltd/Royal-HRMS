"use client";

// Settings -> Smart Geo: switch the company on, pick a branch, then turn people on or off (one by one or ticked together) and manage their phones.
// The server checks scope and permission on every call; this screen only shows what it is allowed to. A refusal (403) shows a plain notice.
import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoBranches } from "@/hooks/useSmartGeoBranches";
import { useSmartGeoEmployees } from "@/hooks/useSmartGeoEmployees";
import type { SmartGeoEmployee } from "@/types/smartGeo";
import BranchPicker from "./BranchPicker";
import BulkBar from "./BulkBar";
import EmployeeTable, { type RowAction } from "./EmployeeTable";
import SmartGeoActionDialogs, { type PendingAction } from "./SmartGeoActionDialogs";
import SmartGeoMasterCard from "./SmartGeoMasterCard";

const REFUSED = 403;

function personRef(employee: SmartGeoEmployee) {
  return { employeeId: employee.employeeId, name: employee.name };
}

export default function SmartGeoScreen() {
  const t = useT();
  const branchList = useSmartGeoBranches();
  const [branchId, setBranchId] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [action, setAction] = useState<PendingAction | null>(null);
  const employees = useSmartGeoEmployees(branchId, 1, search.trim());
  const rows = employees.page?.results ?? [];
  const branch = branchList.branches.find(item => item.branchId === branchId);
  const canTurnOn = Boolean(branch?.hasGeofence && branch.isActive);

  if (branchList.status === REFUSED) {
    return <div className="alert alert-warn" role="alert"><i className="ti ti-lock" /><span>{t("You do not have access to Smart Geo. Ask an administrator to give your position the Smart Geo manager permission.")}</span></div>;
  }

  function chooseBranch(next: number | null) { setBranchId(next); setSelected(new Set()); }
  function toggle(employeeId: string) {
    setSelected(current => { const next = new Set(current); if (!next.delete(employeeId)) next.add(employeeId); return next; });
  }
  function handleRowAction(kind: RowAction, employee: SmartGeoEmployee) {
    if (kind === "phoneCode") setAction({ kind: "phoneCode", person: personRef(employee) });
    else if (kind === "removePhone") setAction({ kind: "removePhone", person: personRef(employee) });
    else setAction({ kind: "setEnabled", isEnabled: kind === "turnOn", people: [personRef(employee)] });
  }
  function handleBulk(isEnabled: boolean, sendCodes = false) {
    setAction({ kind: "setEnabled", isEnabled, sendCodes, people: rows.filter(row => selected.has(row.employeeId)).map(personRef) });
  }
  function closeAction() { setAction(null); setSelected(new Set()); }

  return (
    <>
      <SmartGeoMasterCard />
      <div className="card">
        <div className="card-header"><div className="card-title"><i className="ti ti-building" /> {t("People by branch")}</div></div>
        <div className="card-body">
          {branchList.error && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the branches.")}</p>}
          <BranchPicker branches={branchList.branches} branchId={branchId} onChange={chooseBranch} />
          {branchId !== null && (
            <>
              <input
                className="field-input" style={{ marginBottom: 12 }} type="search" value={search} placeholder={t("Search by name or employee code")}
                aria-label={t("Search by name or employee code")} onChange={event => { setSearch(event.target.value); setSelected(new Set()); }}
              />
              <BulkBar count={selected.size} canTurnOn={canTurnOn} onTurnOn={() => handleBulk(true)} onTurnOnWithCodes={() => handleBulk(true, true)} onTurnOff={() => handleBulk(false)} onClear={() => setSelected(new Set())} />
              <EmployeeTable
                rows={rows} isLoading={employees.loading} selected={selected} canChange onToggle={toggle}
                onToggleAll={isChecked => setSelected(isChecked ? new Set(rows.map(row => row.employeeId)) : new Set())} onAction={handleRowAction}
              />
              {employees.page && employees.page.count > rows.length && (
                <p style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Showing the first {shown} of {total} people. Narrow the search to see the others.", { shown: rows.length, total: employees.page.count })}</p>
              )}
            </>
          )}
        </div>
      </div>
      {branchId !== null && (
        <SmartGeoActionDialogs
          branchId={branchId} action={action} onClose={closeAction}
          onChanged={() => { employees.refetch(); branchList.refetch(); }}
        />
      )}
    </>
  );
}
