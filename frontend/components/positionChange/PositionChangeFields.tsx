"use client";

// What the manager fills in: change type, effective date, new department / position / reporting manager, reason and comments.
// Positions are existing, vacant seats only; the department always follows the position, so choosing one narrows or sets the other.

import SearchableSelect from "@/components/SearchableSelect";
import DateInput from "@/components/shared/DateInput";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeForm } from "@/hooks/usePositionChangeForm";
import { formatDate } from "@/lib/formatDate";
import { MAX_COMMENTS_LENGTH, MAX_REASON_LENGTH, effectiveDateLimits, seatOptions, todayIso } from "@/lib/positionChange";
import type { PositionChangeFormData, PositionChangeValues } from "@/types/positionChange";

interface Props {
  form: PositionChangeForm;
  data: PositionChangeFormData;
}

function Required() { return <span className="req">*</span>; }

export default function PositionChangeFields({ form, data }: Props) {
  const t = useT();
  const { values, edit, seats, options } = form;
  const limits = effectiveDateLimits(data, todayIso());
  const seat = seats.find(candidate => candidate.id === values.new_position);
  const isSeatTaken = values.new_position !== "" && !seat && !options.loading && options.data !== null;
  const messageFor = (field: keyof PositionChangeValues) => {
    const message = form.missing[field] || form.fieldErrors[field];
    return message ? t(message) : null;
  };
  const positionError = messageFor("new_position") ?? (isSeatTaken ? t("This position is not vacant on the effective date. Choose another one.") : null);

  return (
    <>
      <div className="sechead">{t("POSITION & REPORTING")}</div>
      <div className="g2">
        <div className="f">
          <label htmlFor="pcr-type">{t("Change type")} <Required /></label>
          <select id="pcr-type" className="finput" value={values.change_type} onChange={event => edit("change_type", event.target.value)}>
            <option value="">{t("Select")}</option>
            {data.change_types.map(type => <option key={type.value} value={type.value}>{t(type.label)}</option>)}
          </select>
          <FieldError message={messageFor("change_type")} />
        </div>
        <div className="f">
          <label htmlFor="pcr-date">{t("Effective date")} <Required /></label>
          <DateInput id="pcr-date" className="finput" value={values.effective_date} min={limits.min} max={limits.max} onChange={iso => edit("effective_date", iso)} />
          <FieldError message={messageFor("effective_date")} />
          <div className="hint">{t("From {min} to {max}.", { min: formatDate(limits.min), max: formatDate(limits.max) })}</div>
        </div>
        <div className="f">
          <label>{t("New department")} <span className="tag">{t("IF APPLICABLE")}</span></label>
          <SearchableSelect value={values.new_org_unit} onChange={value => edit("new_org_unit", value)} placeholder={t("All departments")}
            options={[{ value: "", label: t("All departments") }, ...(options.data?.org_units ?? []).map(unit => ({ value: unit.id, label: unit.name }))]} />
          <FieldError message={messageFor("new_org_unit")} />
        </div>
        <div className="f">
          <label>{t("New position")} <Required /></label>
          <SearchableSelect value={values.new_position} onChange={value => edit("new_position", value)} placeholder={options.loading ? t("Loading…") : t("Select a vacant position")}
            options={seatOptions(seats, values.new_org_unit)} />
          <FieldError message={positionError} />
          {options.error && <FieldError message={t(options.error)} />}
          <div className="hint">{t("Only positions that are vacant on the effective date are listed.")}</div>
        </div>
        <div className="f">
          <label>{t("New reporting manager")} <span className="tag">{t("IF APPLICABLE")}</span></label>
          <SearchableSelect value={values.new_reporting_manager} disabled={seat?.can_manage_team === true} onChange={value => edit("new_reporting_manager", value)} placeholder={t("Keep current")}
            options={[{ value: "", label: t("Keep current") }, ...(options.data?.managers ?? []).map(person => ({ value: person.id, label: `${person.name} (${person.employee_id})` }))]} />
          <FieldError message={messageFor("new_reporting_manager")} />
          {seat?.can_manage_team && <div className="hint">{t("The new position manages a team, so it has no reporting manager.")}</div>}
        </div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("REASON")}</div>
      <LongText id="pcr-reason" label={t("Reason for change")} isRequired value={values.reason} limit={MAX_REASON_LENGTH} error={messageFor("reason")}
        hint={t("If the request is approved, the employee sees this reason in their position history.")} onChange={value => edit("reason", value)} />
      <LongText id="pcr-comments" label={t("Additional comments")} value={values.comments} limit={MAX_COMMENTS_LENGTH} error={messageFor("comments")}
        hint={t("Only HR sees these.")} onChange={value => edit("comments", value)} />
      {data.is_admin_override && (
        <LongText id="pcr-override" label={t("Why an administrator raises this")} isRequired value={values.override_reason} limit={MAX_REASON_LENGTH} error={messageFor("override_reason")}
          hint={t("This employee has no reporting manager. The exception is recorded in the audit log, and somebody else has to approve it.")} onChange={value => edit("override_reason", value)} />
      )}
    </>
  );
}

interface LongTextProps {
  id: string;
  label: string;
  value: string;
  limit: number;
  error: string | null;
  hint: string;
  isRequired?: boolean;
  onChange: (value: string) => void;
}

function LongText({ id, label, value, limit, error, hint, isRequired = false, onChange }: LongTextProps) {
  return (
    <div className="f">
      <label htmlFor={id}>{label} {isRequired && <Required />}</label>
      <textarea id={id} className="finput pcr-area" rows={3} maxLength={limit} value={value} onChange={event => onChange(event.target.value)} />
      <FieldError message={error} />
      <div className="hint">{hint}</div>
    </div>
  );
}
