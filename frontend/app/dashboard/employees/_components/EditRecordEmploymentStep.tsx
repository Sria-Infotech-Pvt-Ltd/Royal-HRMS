"use client";

// Edit record > Employment — the reference layout: JOB DETAILS / POSITION & REPORTING / WORK SETUP / COMPENSATION /
// SKILLS & EXPERTISE (primary and secondary skills, saved to the employee's skills on Save changes).
// The position is shown but never edited here (it changes through an approved request, components/positionChange); org unit and grade
// follow it. Weekly off, shift, attendance scheme, leave plan, salary
// structure and work email have no post-hire write path yet (see the note at the top of EditRecordModal.tsx):
// they render and can be changed here but are not sent on save.

import { useMemo } from "react";
import MasterDataHint from "@/components/masterData/MasterDataHint";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import type { EmploymentDraft } from "../../hire/[hireActionId]/_components/EmploymentStep";
import { useEmploymentLookups } from "@/hooks/useEmploymentLookups";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";
import SkillsExpertiseSection from "@/components/employees/SkillsExpertiseSection";

const WORK_MODES: [string, string][] = [["office", "Office"], ["hybrid", "Hybrid"], ["remote", "Remote"]];
const ATTENDANCE_SCHEMES: [string, string][] = [["standard", "Standard – Office"], ["flexible", "Flexible"], ["shift_based", "Shift-based"]];
const PROBATION_MONTHS = [3, 6, 12];
const NOTICE_DAYS = [15, 30, 45, 60, 90];

interface Props {
  value: EmploymentDraft;
  onChange: (next: EmploymentDraft) => void;
  positionTitle: string;
  orgUnitName: string;
}

function addMonthsIso(isoDate: string, months: number): string {
  if (!isoDate || !months) return "";
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1 + months, day)).toISOString().slice(0, 10);
}

function Required() { return <span className="req">*</span>; }
function Tag({ text }: { text: string }) { return <span className="tag">{text}</span>; }

export default function EditRecordEmploymentStep({ value, onChange, positionTitle, orgUnitName }: Props) {
  const t = useT();
  const { lists: lookups, stateOf } = useEmploymentLookups();
  const managerCount = lookups.people.filter(person => person.uuid).length;
  const set = <K extends keyof EmploymentDraft>(key: K, next: EmploymentDraft[K]) => onChange({ ...value, [key]: next });

  const currentPosition = useMemo(
    () => lookups.positions.find(p => p.title === positionTitle && p.org_unit_name === orgUnitName),
    [lookups.positions, positionTitle, orgUnitName],
  );
  const unitName = currentPosition?.org_unit_name ?? orgUnitName;
  const band = currentPosition ? [currentPosition.grade, currentPosition.job_template_name].filter(Boolean).join(" · ") : "";

  const confirmationDate = addMonthsIso(value.date_of_joining ?? "", Number(value.probation_period_months) || 0);

  return (
    <div className="mstep on">
      <div className="sechead">{t("JOB DETAILS")}</div>
      <div className="g3">
        <div className="f"><label>{t("Date of joining")} <Required /></label>
          <DateInput className="finput" value={value.date_of_joining ?? ""} onChange={iso => set("date_of_joining", iso)} /></div>
        <div className="f"><label>{t("Work email")} <Tag text={t("ASSIGN WHEN READY")} /></label>
          <input type="email" className="finput" value={value.work_email} onChange={e => set("work_email", e.target.value)} placeholder="name@company.example" />
          <div className="hint">{t("Separate from the personal email used for preboarding.")}</div></div>
        <div className="f"><label>{t("Employment type")} <Required /></label>
          <select className="finput" value={value.employment_type} onChange={e => set("employment_type", e.target.value)}>
            <option value="">{t("Select")}</option>
            {value.employment_type && !EMPLOYMENT_TYPES.includes(value.employment_type) && <option value={value.employment_type}>{value.employment_type}</option>}
            {EMPLOYMENT_TYPES.map(type => <option key={type} value={type}>{t(type)}</option>)}
          </select></div>
        <div className="f"><label>{t("Probation period")}</label>
          <select className="finput" value={value.probation_period_months} onChange={e => set("probation_period_months", e.target.value)}>
            <option value="">{t("None")}</option>
            {PROBATION_MONTHS.map(months => <option key={months} value={months}>{t("{count} months", { count: months })}</option>)}
          </select></div>
        <div className="f"><label>{t("Confirmation date")} <Tag text={t("AUTO")} /></label>
          <DateInput className="finput auto" readOnly value={confirmationDate} onChange={() => {}} /></div>
        <div className="f"><label>{t("Notice period")}</label>
          <select className="finput" value={value.notice_period_days} onChange={e => set("notice_period_days", e.target.value)}>
            <option value="">{t("None")}</option>
            {NOTICE_DAYS.map(days => <option key={days} value={days}>{t("{count} days", { count: days })}</option>)}
          </select></div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("POSITION & REPORTING")}</div>
      <div className="g3">
        <div className="f"><label>{t("Position")} <Tag text={t("read-only")} /></label>
          <input className="finput auto" readOnly value={positionTitle || t("Not assigned")} aria-label={t("Position")} />
          <div className="hint">{positionTitle
            ? t("A new position or department goes through Change position on the employee's record, with HR approval.")
            : t("A first position is assigned in Organization Management.")}</div></div>
        <div className="f"><label>{t("Org unit")} <Tag text={t("FROM POSITION")} /></label>
          <input className="finput auto" disabled value={unitName} placeholder={t("Set by position")} /></div>
        <div className="f"><label>{t("Grade / band")} <Tag text={t("FROM POSITION")} /></label>
          <input className="finput auto" disabled value={band} placeholder={t("Set by position")} /></div>
        <div className="f"><label>{t("Reporting manager")} <Required /> <Tag text={t("FROM UNIT")} /></label>
          <select className="finput" value={value.reporting_manager_id} onChange={e => set("reporting_manager_id", e.target.value)}>
            <option value="">{t("Assign later")}</option>
            {lookups.people.filter(p => p.uuid).map(p => <option key={p.uuid} value={p.uuid}>{p.full_name}</option>)}
          </select>
          <MasterDataHint kind="employee" count={managerCount} list={stateOf("people")} />
          {!value.reporting_manager_id && (
            <div className="hint" style={{ color: "var(--crit)", fontWeight: 600 }}>
              {t("No manager mapped to {unit} — assign later and HR will set it.", { unit: unitName || t("this unit") })}
            </div>
          )}</div>
        <div className="f"><label>{t("Dotted-line manager")} <Tag text={t("OPTIONAL")} /></label>
          <select className="finput" value={value.dotted_line_manager_id} onChange={e => set("dotted_line_manager_id", e.target.value)}>
            <option value="">{t("None")}</option>
            {lookups.people.filter(p => p.uuid).map(p => <option key={p.uuid} value={p.uuid}>{p.full_name}</option>)}
          </select>
          <MasterDataHint kind="employee" count={managerCount} list={stateOf("people")} />
          <div className="hint">{t("Any unit — cross-functional reporting.")}</div></div>
        <div className="f"><label>{t("Cost center")} <Tag text={t("FROM UNIT")} /></label>
          <input className="finput auto" disabled value="" placeholder={t("Set by position")} /></div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("WORK SETUP")}</div>
      <div className="g3">
        <div className="f"><label>{t("Company Code")}</label>
          <select className="finput" value={value.branch} onChange={e => set("branch", e.target.value)}>
            {/* No blank choice once a branch is set: saving a blank would clear the employee's Company Code. */}
            {!value.branch && <option value="">{t("Select")}</option>}
            {value.branch && !lookups.branches.some(b => b.branch_name === value.branch) && <option value={value.branch}>{value.branch}</option>}
            {lookups.branches.map(b => <option key={b.id} value={b.branch_name}>{b.branch_code ? `${b.branch_name} (${b.branch_code})` : b.branch_name}</option>)}
          </select>
          <MasterDataHint kind="branch" count={lookups.branches.length} list={stateOf("branches")} />
          <div className="hint">{t("On save, the work location below follows the new Company Code unless it was entered by hand.")}</div></div>
        <div className="f"><label>{t("Work location")} <Tag text={t("FROM COMPANY CODE")} /></label>
          <input className="finput auto" disabled value={value.work_location} placeholder={t("Set from the Company Code address")} />
          <div className="hint">{t("Follows the Company Code; a value entered earlier is kept until the Company Code changes.")}</div></div>
        <div className="f"><label>{t("Work mode")}</label>
          <select className="finput" value={value.work_mode} onChange={e => set("work_mode", e.target.value)}>
            <option value="">{t("Select")}</option>
            {WORK_MODES.map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
          </select></div>
        <div className="f"><label>{t("Shift")}</label>
          <select className="finput" value={value.working_hours_policy} onChange={e => set("working_hours_policy", e.target.value)}>
            <option value="">{t("Company default")}</option>
            {lookups.shiftPolicies.map(policy => <option key={policy.id} value={policy.id}>{policy.name}</option>)}
          </select>
          <MasterDataHint kind="workingHours" count={lookups.shiftPolicies.length} list={stateOf("shiftPolicies")} /></div>
        <div className="f"><label>{t("Weekly off")}</label>
          <select className="finput" value={value.weekly_off_policy} onChange={e => set("weekly_off_policy", e.target.value)}>
            <option value="">{t("Company default")}</option>
            {lookups.weeklyPolicies.map(policy => <option key={policy.id} value={policy.id}>{policy.name}</option>)}
          </select>
          <MasterDataHint kind="weeklyOffPattern" count={lookups.weeklyPolicies.length} list={stateOf("weeklyPolicies")} /></div>
        <div className="f"><label>{t("Attendance scheme")} <Required /></label>
          <select className="finput" value={value.attendance_scheme} onChange={e => set("attendance_scheme", e.target.value)}>
            {ATTENDANCE_SCHEMES.map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
          </select></div>
        <div className="f"><label>{t("Leave balances")} <Tag text={t("FROM POLICY")} /></label>
          <input className="finput auto" disabled value={t("Automatic")} />
          <div className="hint">{t("Credited from the leave policy by Company Code, gender and service period; not chosen per employee.")}</div></div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("COMPENSATION")}</div>
      <div className="g3">
        <div className="f"><label>{t("Pay group")}</label>
          <input className="finput auto" disabled value={t("Monthly – India")} /></div>
        <div className="f"><label>{t("Salary structure")} <Tag text={t("OPTIONAL")} /></label>
          <select className="finput" value={value.salary_structure} onChange={e => set("salary_structure", e.target.value)}>
            <option value="">{t("Not assigned")}</option>
            {lookups.structures.map(structure => <option key={structure.id} value={structure.id}>{structure.name}</option>)}
          </select>
          <MasterDataHint kind="salaryStructure" count={lookups.structures.length} list={stateOf("structures")} /></div>
        <div className="f"><label>{t("Annual fixed CTC")} <span className="own hr">HR</span></label>
          <div className="prefix"><span>₹</span>
            <input type="number" className="finput" min={0} max={100000000} step={1000} value={value.annual_ctc}
              onChange={e => set("annual_ctc", e.target.value)} placeholder="800000" /></div>
          <div className="hint">{t("Total fixed cost to company per year, excluding variable pay and bonus.")}</div></div>
      </div>

      <SkillsExpertiseSection value={value} onChange={skills => onChange({ ...value, ...skills })} />
    </div>
  );
}
