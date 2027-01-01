"use client";

// Edit record > Employment — the reference layout: JOB DETAILS / POSITION & REPORTING / WORK SETUP / COMPENSATION /
// SKILLS & EXPERTISE (primary and secondary skills, saved to the employee's skills on Save changes).
// The position and org unit have their own form (EditRecordPositionFields), saved apart from this screen; the grade and the reporting
// manager follow them. The date of joining is fixed once somebody is hired. The employment type and the Company Code change only with
// "Perform an action", which asks for a reason and an effective date. All of these are shown and never sent. The shift comes from the
// company's working hours and is not kept per employee.

import { useMemo } from "react";
import ApproverSelect from "@/components/approvals/ApproverSelect";
import AutomaticPerson from "@/components/approvals/AutomaticPerson";
import MasterDataHint from "@/components/masterData/MasterDataHint";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";
import type { EmploymentDraft } from "../../hire/[hireActionId]/_components/EmploymentStep";
import { useApproverOptions } from "@/hooks/useApproverOptions";
import { useEmploymentLookups } from "@/hooks/useEmploymentLookups";
import EditRecordPositionFields from "./EditRecordPositionFields";
import { NOTICE_DAYS, PROBATION_MONTHS, noticeLabel, periodChoices, probationEnd, probationLabel } from "@/lib/employmentTerms";
import SkillsExpertiseSection from "@/components/employees/SkillsExpertiseSection";

const WORK_MODES: [string, string][] = [["office", "Office"], ["hybrid", "Hybrid"], ["remote", "Remote"]];
const ATTENDANCE_SCHEMES: [string, string][] = [["standard", "Standard – Office"], ["flexible", "Flexible"], ["shift_based", "Shift-based"]];

type HeldPerson = { uuid: string | null; name: string | null } | null;

interface Props {
  employeeCode: string;
  value: EmploymentDraft;
  onChange: (next: EmploymentDraft) => void;
  positionTitle: string;
  orgUnitName: string;
  onPositionChanged: () => void;
  /** From the organisation chart; "" while nobody is placed above the position. */
  reportingManagerName?: string;
  /** The person on record: they stay visible by name even when the list does not hold them. */
  currentDottedLineManager?: HeldPerson;
  /** The weekly-off pattern needs its own permission on the server; without it the held pattern is only shown. */
  canChangeWeeklyOff?: boolean;
  weeklyOffName?: string;
  /** The company's notice during probation, and the days that apply after confirmation when none are agreed here. */
  noticeDuringProbation?: number;
  companyNotice?: number;
}

function Required() { return <span className="req">*</span>; }
function Tag({ text }: { text: string }) { return <span className="tag">{text}</span>; }

export default function EditRecordEmploymentStep(props: Props) {
  const { value, onChange, positionTitle, orgUnitName, canChangeWeeklyOff = true, weeklyOffName = "", noticeDuringProbation, companyNotice } = props;
  const t = useT();
  const { lists: lookups, stateOf } = useEmploymentLookups();
  const dottedLine = useApproverOptions("dotted_line", props.employeeCode);
  const { reportingManagerName = "", currentDottedLineManager: held } = props;
  const set = <K extends keyof EmploymentDraft>(key: K, next: EmploymentDraft[K]) => onChange({ ...value, [key]: next });

  const currentPosition = useMemo(
    () => lookups.positions.find(p => p.title === positionTitle && p.org_unit_name === orgUnitName),
    [lookups.positions, positionTitle, orgUnitName],
  );
  const unitName = currentPosition?.org_unit_name ?? orgUnitName;
  const band = currentPosition ? [currentPosition.grade, currentPosition.job_template_name].filter(Boolean).join(" · ") : "";

  const confirmationDate = probationEnd(value.date_of_joining ?? "", value.probation_period_months);

  return (
    <div className="mstep on">
      <div className="sechead">{t("JOB DETAILS")}</div>
      <div className="g3">
        <div className="f"><label>{t("Date of joining")} <Tag text={t("read-only")} /></label>
          <DateInput className="finput auto" readOnly value={value.date_of_joining ?? ""} onChange={() => {}} />
          <div className="hint">{t("Fixed once the employee has joined.")}</div></div>
        <div className="f"><label>{t("Employment type")} <Tag text={t("read-only")} /></label>
          <input className="finput auto" readOnly aria-label={t("Employment type")} value={value.employment_type ? t(value.employment_type) : ""} placeholder={t("Not assigned")} />
          <div className="hint">{t("Changes with Perform an action, with a reason and an effective date.")}</div></div>
        <div className="f"><label>{t("Probation period")}</label>
          <select className="finput" value={value.probation_period_months} onChange={e => set("probation_period_months", e.target.value)}>
            <option value="">{t("None")}</option>
            {periodChoices(PROBATION_MONTHS, value.probation_period_months).map(months => <option key={months} value={months}>{probationLabel(months)}</option>)}
          </select></div>
        <div className="f"><label>{t("Confirmation date")} <Tag text={t("AUTO")} /></label>
          <DateInput className="finput auto" readOnly value={confirmationDate} onChange={() => {}} /></div>
        <div className="f"><label>{t("Notice period after confirmation")}</label>
          <select className="finput" value={value.notice_period_days} onChange={e => set("notice_period_days", e.target.value)}>
            <option value="">{t("Company rule")}{value.notice_period_days === "" && companyNotice !== undefined ? ` (${noticeLabel(companyNotice)})` : ""}</option>
            {periodChoices(NOTICE_DAYS, value.notice_period_days).map(days => <option key={days} value={days}>{noticeLabel(days)}</option>)}
          </select>
          {noticeDuringProbation !== undefined && <div className="hint">{t("During probation it is always {count} days.", { count: noticeDuringProbation })}</div>}</div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("POSITION & REPORTING")}</div>
      <div className="g3">
        <EditRecordPositionFields employeeCode={props.employeeCode} positionTitle={positionTitle} unitName={unitName} onChanged={props.onPositionChanged} />
        <div className="f"><label>{t("Grade / band")} <Tag text={t("FROM POSITION")} /></label>
          <input className="finput auto" disabled value={band} placeholder={t("Set by position")} /></div>
        <AutomaticPerson label={t("Reporting manager")} source={t("FROM ORG CHART")}
          answer={{ user: reportingManagerName ? { full_name: reportingManagerName, role: "" } : null, message: reportingManagerName ? "" : t("No manager is placed above this position in the organisation chart yet.") }}
          hint={t("Decides promotions and appraisals. Changes by itself with the organisation chart.")} />
        <ApproverSelect label={t("Dotted-line manager")} value={value.dotted_line_manager_id} onChange={next => set("dotted_line_manager_id", next)}
          options={dottedLine.options} list={dottedLine} placeholder={t("None: the reporting manager does it")}
          assigned={held?.uuid ? { id: held.uuid, full_name: held.name ?? "", role: "" } : null}
          hint={t("Runs the daily work and approves attendance, leave and other daily requests first.")} />
        <div className="f"><label>{t("Cost center")} <Tag text={t("FROM UNIT")} /></label>
          <input className="finput auto" disabled value="" placeholder={t("Set by position")} /></div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("WORK SETUP")}</div>
      <div className="g3">
        <div className="f"><label>{t("Company Code")} <Tag text={t("read-only")} /></label>
          <input className="finput auto" readOnly aria-label={t("Company Code")} value={value.branch} placeholder={t("Not assigned")} />
          <div className="hint">{t("Changes with Perform an action, with a reason and an effective date.")}</div></div>
        <div className="f"><label>{t("Work location")} <Tag text={t("FROM COMPANY CODE")} /></label>
          <input className="finput auto" disabled value={value.work_location} placeholder={t("Set from the Company Code address")} />
          <div className="hint">{t("Follows the Company Code; a value entered earlier is kept until the Company Code changes.")}</div></div>
        <div className="f"><label>{t("Work mode")}</label>
          <select className="finput" value={value.work_mode} onChange={e => set("work_mode", e.target.value)}>
            <option value="">{t("Select")}</option>
            {WORK_MODES.map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
          </select></div>
        <div className="f"><label>{t("Shift")} <Tag text={t("FROM POLICY")} /></label>
          <input className="finput auto" disabled value={t("Company default")} />
          <div className="hint">{t("Set for the whole company in the working hours settings.")}</div></div>
        <div className="f"><label>{t("Weekly off")}</label>
          <select className="finput" value={value.weekly_off_policy} disabled={!canChangeWeeklyOff} onChange={e => set("weekly_off_policy", e.target.value)}>
            {/* A pattern that is assigned can be replaced, not removed, so the default is offered only while none is. */}
            {!value.weekly_off_policy && <option value="">{t("Company default")}</option>}
            {value.weekly_off_policy && !lookups.weeklyPolicies.some(policy => policy.id === value.weekly_off_policy) && <option value={value.weekly_off_policy}>{weeklyOffName || t("Current pattern")}</option>}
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

      <SkillsExpertiseSection value={value} jobTitle={positionTitle} onChange={skills => onChange({ ...value, ...skills })} />
    </div>
  );
}
