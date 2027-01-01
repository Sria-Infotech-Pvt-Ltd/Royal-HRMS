"use client";

// The fields of the two actions that change a protected detail from an effective date: the employment type, and the org assignment
// (dotted-line manager, Company Code, work location).

import SearchableSelect from "@/components/SearchableSelect";
import MasterDataHint, { type MasterListState } from "@/components/masterData/MasterDataHint";
import { useT } from "@/hooks/useI18n";
import type { PerformActionForm } from "@/hooks/usePerformActionForm";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";
import type { FieldOption } from "../../_data";

function Optional() {
  const t = useT();
  return <span className="text-muted" style={{ fontWeight: 400 }}>{t("(optional)")}</span>;
}

export function EmploymentTypeFields({ form, currentType }: { form: PerformActionForm; currentType: string }) {
  const t = useT();
  const { employmentType, reason, reasonNote } = form.values;
  return (
    <>
      <div className="g2">
        <div className="f">
          <label htmlFor="action-employment-type">{t("New employment type")} <span className="req">*</span></label>
          <select id="action-employment-type" className="finput" value={employmentType} onChange={event => form.setEmploymentType(event.target.value)}>
            <option value="">{t("Select")}</option>
            {EMPLOYMENT_TYPES.filter(type => type !== currentType).map(type => <option key={type} value={type}>{t(type)}</option>)}
          </select>
        </div>
        <div className="f">
          <label htmlFor="action-reason-note">{t("Note")} {reason === "other" ? <span className="req">*</span> : <Optional />}</label>
          <input id="action-reason-note" className="finput" maxLength={300} value={reasonNote} onChange={event => form.setReasonNote(event.target.value)} />
        </div>
      </div>
      <div className="hint">{t("To make somebody permanent after probation or an internship, use Confirmation: it also gives the permanent ID, the salary and the letters.")}</div>
    </>
  );
}

interface OrgAssignmentFieldsProps {
  form: PerformActionForm;
  /** False for a request that HR approves: it can only ask for another work location. */
  isDirect: boolean;
  managerOptions: FieldOption[];
  managerList: MasterListState;
  branchOptions: FieldOption[];
  branchList: MasterListState;
}

export function OrgAssignmentFields({ form, isDirect, managerOptions, managerList, branchOptions, branchList }: OrgAssignmentFieldsProps) {
  const t = useT();
  const { dottedLineManagerId, branch, workLocation } = form.values;
  return (
    <>
      <div className={isDirect ? "g3" : "g2"}>
        {isDirect && (
          <>
            <div className="f">
              <label>{t("Dotted-line manager")} <Optional /></label>
              <SearchableSelect value={dottedLineManagerId} onChange={form.setDottedLineManagerId} inputClassName="finput" placeholder={t("Keep current")} options={managerOptions} master={{ kind: "employee", list: managerList }} />
            </div>
            <div className="f">
              <label htmlFor="action-branch">{t("Company Code")} <Optional /></label>
              <select id="action-branch" className="finput" value={branch} onChange={event => form.setBranch(event.target.value)}>
                <option value="">{t("Keep current")}</option>
                {branchOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
              <MasterDataHint kind="branch" count={branchOptions.length} list={branchList} />
            </div>
          </>
        )}
        <div className="f">
          <label htmlFor="action-location">{t("Work location")} <Optional /></label>
          <input id="action-location" type="text" maxLength={150} value={workLocation} onChange={event => form.setWorkLocation(event.target.value)} className="finput" placeholder={t("e.g. Hyderabad HQ")} />
        </div>
      </div>
      {isDirect && <div className="hint">{t("Without a work location of its own, a new Company Code also brings its address as the work location.")}</div>}
      <div className="hint">{t("The reporting manager follows the organisation chart. A new position or department goes through Change position on the employee's record.")}</div>
    </>
  );
}
