"use client";

// Edit record > Employment > Position and Org unit. Whoever may change them (a superuser, somebody an administrator allowed to, or the
// reporting manager, whose change goes to HR) searches the vacant positions right here; the pick opens the change form, which asks for
// the date and the reason and saves it. This screen's own Save never touches the position.

import { useState } from "react";
import SearchableSelect from "@/components/SearchableSelect";
import PositionChangeFormModal, { OpenRequestNote } from "@/components/positionChange/PositionChangeFormModal";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { usePositionChangeState } from "@/hooks/usePositionChangeState";
import { API } from "@/lib/api/endpoints";
import { seatOptions } from "@/lib/positionChange";
import type { PositionChangeOptions, PositionPick } from "@/types/positionChange";

interface Props {
  employeeCode: string;
  positionTitle: string;
  unitName: string;
  /** The position was changed or requested: read the record again. */
  onChanged: () => void;
}

export default function EditRecordPositionFields({ employeeCode, positionTitle, unitName, onChanged }: Props) {
  const t = useT();
  const change = usePositionChangeState(employeeCode);
  const state = change.data;
  const canPick = state?.can_raise === true && state.open_request === null;
  const options = useFetch<PositionChangeOptions>(canPick ? API.employees.positionChangeOptions(employeeCode) : null);
  const [pick, setPick] = useState<PositionPick | null>(null);
  const seats = options.data?.positions ?? [];
  const held = { value: "", label: positionTitle || t("Not assigned") };
  const heldUnit = { value: "", label: unitName || t("Not assigned") };

  if (!canPick) {
    return (
      <>
        <ReadOnly label={t("Position")} tag={t("read-only")} value={held.label}
          hint={positionTitle ? t("Changed by an administrator, or by whoever an administrator allows to change positions.") : t("A first position is assigned in Organization Management.")}>
          {state?.open_request && <OpenRequestNote openRequest={state.open_request} />}
        </ReadOnly>
        <ReadOnly label={t("Org unit")} tag={t("FROM POSITION")} value={heldUnit.label} />
      </>
    );
  }
  const placeholder = options.loading ? t("Loading…") : t("Select a vacant position");
  return (
    <>
      <div className="f">
        <label>{t("Position")}</label>
        <SearchableSelect value="" placeholder={placeholder} searchPlaceholder={t("Search vacant positions…")} options={[held, ...seatOptions(seats, "")]}
          onChange={seatId => {
            const seat = seats.find(candidate => candidate.id === seatId);
            if (seat) setPick({ new_position: seat.id, new_org_unit: seat.org_unit_id });
          }} />
        <div className="hint">{state.is_direct
          ? t("You may change the position directly. No approval is needed, and the change is recorded.")
          : t("Pick a vacant position to request the change. It takes effect when HR approves it.")}</div>
      </div>
      <div className="f">
        <label>{t("Org unit")}</label>
        <SearchableSelect value="" placeholder={placeholder} searchPlaceholder={t("Search org units…")} options={[heldUnit, ...(options.data?.org_units ?? []).map(unit => ({ value: unit.id, label: unit.name }))]}
          onChange={unitId => { if (unitId) setPick({ new_position: "", new_org_unit: unitId }); }} />
        <div className="hint">{t("Only org units with a vacant position are listed. The org unit follows the position.")}</div>
      </div>
      {pick && (
        <PositionChangeFormModal employeeCode={employeeCode} pick={pick} onClose={() => setPick(null)}
          onSaved={() => { change.refetchQuietly(); options.refetch(); onChanged(); }} />
      )}
    </>
  );
}

function ReadOnly({ label, tag, value, hint, children }: { label: string; tag: string; value: string; hint?: string; children?: React.ReactNode }) {
  return (
    <div className="f"><label>{label} <span className="tag">{tag}</span></label>
      <input className="finput auto" readOnly value={value} aria-label={label} />
      {children}
      {hint && <div className="hint">{hint}</div>}</div>
  );
}
