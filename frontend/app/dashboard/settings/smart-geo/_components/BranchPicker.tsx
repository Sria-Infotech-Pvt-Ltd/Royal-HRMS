"use client";

// Picks the branch to work on and says in one line whether it can be switched on: it needs an office location (geofence) and to be active.
import MasterDataHint, { type MasterListState } from "@/components/masterData/MasterDataHint";
import { useT } from "@/hooks/useI18n";
import type { SmartGeoBranch } from "@/types/smartGeo";

interface BranchPickerProps {
  branches: SmartGeoBranch[];
  branchList: MasterListState;
  branchId: number | null;
  onChange: (branchId: number | null) => void;
}

export default function BranchPicker({ branches, branchList, branchId, onChange }: BranchPickerProps) {
  const t = useT();
  const chosen = branches.find(branch => branch.branchId === branchId);

  return (
    <div>
      <label className="field-label" htmlFor="smart-geo-branch">{t("Branch")}</label>
      <select
        id="smart-geo-branch" className="field-input field-select" value={branchId ?? ""}
        onChange={event => onChange(event.target.value === "" ? null : Number(event.target.value))}
      >
        <option value="">{t("All branches")}</option>
        {branches.map(branch => <option key={branch.branchId} value={branch.branchId}>{branch.name}</option>)}
      </select>
      <MasterDataHint kind="branch" count={branches.length} list={branchList} />
      {chosen && (
        <span style={{ fontSize: 12.5, color: "var(--on-variant)", display: "block", marginTop: 4 }}>
          {t("{enabled} of {total} people are switched on.", { enabled: chosen.enabledCount, total: chosen.employeeCount })}
        </span>
      )}
      {chosen && !chosen.hasGeofence && (
        <div className="alert alert-warn" style={{ marginTop: 8 }}>
          <i className="ti ti-alert-triangle" />
          <span>{t("This branch has no office location set up, so nobody can be switched on. Set its location and radius under Branches first.")}</span>
        </div>
      )}
      {chosen && !chosen.isActive && (
        <div className="alert alert-warn" style={{ marginTop: 8 }}><i className="ti ti-alert-triangle" /><span>{t("This branch is not active.")}</span></div>
      )}
    </div>
  );
}
