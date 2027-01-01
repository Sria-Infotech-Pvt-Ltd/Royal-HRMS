"use client";

// The "fields this <action> may change" bodies for pay change, confirmation and separation in
// PerformActionModal (the others are in EmploymentChangeFields.tsx) — split out purely to keep the orchestrator under the
// file-length guideline; each one is a plain controlled form fragment with
// no fetching or submit logic of its own.

import { useT } from "@/hooks/useI18n";
import type { FieldOption } from "../../_data";
import type { ReasonOption } from "./types";
import MasterDataHint, { type MasterSource } from "@/components/masterData/MasterDataHint";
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

export function ConfirmationFields({ currentStatusLabel, isExtended }: { currentStatusLabel: string; isExtended: boolean }) {
  const t = useT();
  return (
    <div className="g2">
      <div className="f">
        <label>{t("Employee status")}</label>
        <div className="finput" style={{ cursor: "not-allowed", display: "flex", alignItems: "center" }}>
          {isExtended ? t("Stays on probation") : t("{status} → Confirmed", { status: t(currentStatusLabel) })}
        </div>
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
