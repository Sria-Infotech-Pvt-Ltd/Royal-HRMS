"use client";

// The four per-action-type "fields this <action> may change" bodies for
// PerformActionModal — split out purely to keep the orchestrator under the
// file-length guideline; each one is a plain controlled form fragment with
// no fetching or submit logic of its own.

import { useT } from "@/hooks/useI18n";
import type { FieldOption } from "../../_data";
import type { ReasonOption } from "./types";
import SearchableSelect from "@/components/SearchableSelect";
import MasterDataHint, { type MasterListState, type MasterSource } from "@/components/masterData/MasterDataHint";
import DateInput from "@/components/shared/DateInput";

interface SelectFieldProps {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: FieldOption[];
  placeholder: string;
  disabled?: boolean;
  /** Set when the options are master records: an empty list then offers "(+) Add". */
  master?: MasterSource;
}

function SelectField({ label, value, onChange, options, placeholder, disabled, master }: SelectFieldProps) {
  const t = useT();
  return (
    <div className="f">
      <label>{t(label)} <span className="req">*</span></label>
      <select
        value={value}
        onChange={e => onChange(e.target.value)}
        disabled={disabled}
        className="finput"
        style={{ cursor: disabled ? "not-allowed" : "pointer" }}
      >
        <option value="">{t(placeholder)}</option>
        {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {master && <MasterDataHint {...master} count={options.length} />}
    </div>
  );
}

export function ReasonSelect({ reason, setReason, options, actionChosen }: {
  reason: string; setReason: (v: string) => void; options: ReasonOption[]; actionChosen: boolean;
}) {
  const t = useT();
  return (
    <SelectField
      label="Reason"
      value={reason}
      onChange={setReason}
      options={options.map(option => ({ value: option.value, label: t(option.label) }))}
      placeholder={actionChosen ? "Select a reason" : "Select an action first"}
      disabled={!actionChosen}
    />
  );
}

export function OrgAssignmentFields({ managerId, setManagerId, managerOptions, managerList, workLocation, setWorkLocation }: {
  managerId: string; setManagerId: (v: string) => void; managerOptions: FieldOption[]; managerList: MasterListState;
  workLocation: string; setWorkLocation: (v: string) => void;
}) {
  const t = useT();
  return (
    <>
      <div className="g2">
        <div className="f">
          <label>{t("Reporting manager")} <span className="text-muted" style={{ fontWeight: 400 }}>{t("(optional)")}</span></label>
          <SearchableSelect value={managerId} onChange={setManagerId} inputClassName="finput" placeholder={t("Keep current")} options={managerOptions} master={{ kind: "employee", list: managerList }} />
        </div>
        <div className="f">
          <label>{t("Work location")} <span className="text-muted" style={{ fontWeight: 400 }}>{t("(optional)")}</span></label>
          <input type="text" value={workLocation} onChange={e => setWorkLocation(e.target.value)} className="finput" placeholder={t("e.g. Hyderabad HQ")} />
        </div>
      </div>
      <div className="hint">{t("A new position or department goes through Change position on the employee's record, with HR approval.")}</div>
    </>
  );
}

export function PayChangeFields({ annualCtc, setAnnualCtc }: { annualCtc: string; setAnnualCtc: (v: string) => void }) {
  const t = useT();
  return (
    <div className="g2">
      <div className="f">
        <label>{t("Annual CTC (₹)")} <span className="req">*</span></label>
        <input type="number" min={0} step={1000} value={annualCtc} onChange={e => setAnnualCtc(e.target.value)} className="finput" placeholder={t("e.g. 900000")} />
      </div>
    </div>
  );
}

export function ConfirmationFields({ currentStatusLabel }: { currentStatusLabel: string }) {
  const t = useT();
  return (
    <div className="g2">
      <div className="f">
        <label>{t("Employee status")}</label>
        <div className="finput" style={{ cursor: "not-allowed", display: "flex", alignItems: "center" }}>{t("{status} → Confirmed", { status: t(currentStatusLabel) })}</div>
      </div>
    </div>
  );
}

export function SeparationFields({
  separationType, setSeparationType, typeOptions,
  lastWorkingDay, setLastWorkingDay, resultingStatusLabel,
}: {
  separationType: string; setSeparationType: (v: string) => void; typeOptions: FieldOption[];
  lastWorkingDay: string; setLastWorkingDay: (v: string) => void; resultingStatusLabel: string;
}) {
  const t = useT();
  return (
    <div className="g3">
      <SelectField label="Separation type" value={separationType} onChange={setSeparationType} options={typeOptions} placeholder="Select a type" />
      <div className="f">
        <label>{t("Last working day")} <span className="req">*</span></label>
        <DateInput value={lastWorkingDay} onChange={isoDate => setLastWorkingDay(isoDate)} className="finput" />
      </div>
      <div className="f">
        <label>{t("Employee status")}</label>
        <div className="finput" style={{ cursor: "not-allowed", display: "flex", alignItems: "center" }}>{resultingStatusLabel}</div>
      </div>
    </div>
  );
}
