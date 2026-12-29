"use client";

import FieldError from "@/components/shared/FieldError";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";
import { useEffect, type ReactNode } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { rowsOf } from "@/lib/listResponse";
import SearchableSelect from "@/components/SearchableSelect";
import MasterDataHint from "@/components/masterData/MasterDataHint";
import { createLookupSource, useLookupSet } from "@/hooks/useLookupSet";
import SkillsExpertiseSection from "@/components/employees/SkillsExpertiseSection";
import { useT } from "@/hooks/useI18n";

export interface EmploymentDraft {
  employment_type: string;
  work_email: string;
  branch: string;
  reporting_manager_id: string;
  dotted_line_manager_id: string;
  // Hire wizard: the L1 approver (blank = follow the approval rule) and the L2 HR approver (blank = not assigned).
  l1_approver_id?: string;
  hr_id?: string;
  work_location: string;
  work_mode: string;
  probation_period_months: string;
  notice_period_days: string;
  weekly_off_policy: string;
  working_hours_policy: string;
  salary_structure: string;
  annual_ctc: string;
  pay_group: string;
  attendance_scheme: string;
  // Edit record only: the Hire wizard takes these from the hire action instead.
  date_of_joining?: string;
  position?: string;
  // Skills & Expertise: optional lists, saved as the employee's primary and secondary skills.
  primary_skills?: string[];
  secondary_skills?: string[];
}

export const EMPTY_EMPLOYMENT: EmploymentDraft = {
  employment_type: "", work_email: "", branch: "", reporting_manager_id: "", dotted_line_manager_id: "",
  work_location: "", work_mode: "", probation_period_months: "", notice_period_days: "",
  weekly_off_policy: "", working_hours_policy: "", salary_structure: "", annual_ctc: "",
  pay_group: "monthly", attendance_scheme: "standard", primary_skills: [], secondary_skills: [],
};

interface SalaryStructureOption { id: string; name: string; is_default?: boolean; is_active?: boolean }

interface EmploymentLookups {
  branches: { id: number; branch_name: string }[];
  people: { id: string; full_name: string; employee_id: string }[];
  weeklyPolicies: { id: string; name: string }[];
  shiftPolicies: { id: string; name: string }[];
  structures: SalaryStructureOption[];
}

type Paged<T> = { data: { results?: T[] } };
const pagedRows = <T,>(url: string, pageSize: number): Promise<T[]> =>
  clientApi.get<Paged<T>>(url, { params: { page_size: pageSize } }).then(response => response.data.data.results ?? []);

// Kept for the wizard session: reopening this step must not load the same lists again (QA #67).
const EMPLOYMENT_LOOKUPS = createLookupSource<EmploymentLookups>(
  { branches: [], people: [], weeklyPolicies: [], shiftPolicies: [], structures: [] },
  {
    branches: () => pagedRows(API.employees.branches, 100),
    people: () => pagedRows(API.employees.list, 200),
    weeklyPolicies: () => pagedRows(API.attendance.weeklyDayPolicies, 100),
    shiftPolicies: () => pagedRows(API.attendance.workingHoursPolicies, 100),
    // /payroll/structures/ answers with a plain list (same source as Salary Setup); only active structures are offered
    structures: () => clientApi.get<{ data: unknown }>(API.payroll.structures)
      .then(response => rowsOf<SalaryStructureOption>(response.data.data).filter(structure => structure.is_active !== false)),
  },
);

const EMP_TYPES = EMPLOYMENT_TYPES;
const WORK_MODES = [["office", "Office"], ["remote", "Remote"], ["hybrid", "Hybrid"]];
const PAY_GROUPS = [["monthly", "Monthly – India"], ["weekly", "Weekly"], ["biweekly", "Bi-Weekly"], ["daily", "Daily Wage"]];
const ATTENDANCE_SCHEMES = [["standard", "Standard"], ["flexible", "Flexible"], ["shift_based", "Shift-based"]];

interface Props {
  value: EmploymentDraft;
  onChange: (next: EmploymentDraft) => void;
  onSetEmploymentType: (type: string) => void;
  reservedEmployeeId: string;
  positionTitle: string;
  orgUnitName: string;
  grade: string;
  costCenter: string;
  /** Hire wizard only: the Reporting & approvals fields, which replace the plain reporting-manager box. */
  approverSection?: ReactNode;
  /** Messages for fields that failed the step's checks, by field key (the Hire wizard). */
  errors?: Record<string, string>;
}

export default function EmploymentStep({
  value, onChange, onSetEmploymentType, reservedEmployeeId,
  positionTitle, orgUnitName, grade, costCenter, approverSection, errors = {} }: Props) {
  const t = useT();
  /** Marks a field's wrapper so the wizard can find it, and so it shows red while it has a message. */
  const mark = (field: string) => ({ className: "f hw-field", "data-hw-field": field, "data-hw-invalid": errors[field] ? ("true" as const) : undefined });
  const { lists, stateOf } = useLookupSet(EMPLOYMENT_LOOKUPS);
  const { branches, people, weeklyPolicies, shiftPolicies, structures } = lists;

  // Pre-select the default structure until HR picks another one.
  useEffect(() => {
    if (value.salary_structure) return;
    const defaultStructure = structures.find(s => s.is_default);
    if (defaultStructure) onChange({ ...value, salary_structure: defaultStructure.id });
  }, [structures, value, onChange]);

  function set<K extends keyof EmploymentDraft>(key: K, v: EmploymentDraft[K]) {
    onChange({ ...value, [key]: v });
  }

  return (
    <div className="mstep on">
      <div className="sechead">{t("JOB DETAILS")}</div>
      <div className="g3">
        <div {...mark("work_email")}>
          <label>{t("Work email")} <span className="tag">{t("ASSIGN WHEN READY")}</span></label>
          <input type="email" value={value.work_email} onChange={e => set("work_email", e.target.value)} placeholder={t("name@company.example")} className="finput" />
          <FieldError message={errors.work_email} />
          <div className="hint">{t("Separate from the personal email used for preboarding.")}</div>
        </div>
        <div {...mark("employment_type")}>
          <label>{t("Employment type")} <span className="req">*</span></label>
          <select value={value.employment_type}
            onChange={e => onSetEmploymentType(e.target.value)}
            className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("Select")}</option>
            {value.employment_type && !EMP_TYPES.includes(value.employment_type) && <option value={value.employment_type}>{value.employment_type}</option>}
            {EMP_TYPES.map(type => <option key={type} value={type}>{t(type)}</option>)}
          </select>
          <FieldError message={errors.employment_type} />
          {reservedEmployeeId && (
            <div className="hint">
              {t("Employee number reserved: {id}. Changing this reserves a new number for the new type.", { id: reservedEmployeeId })}
            </div>
          )}
        </div>
        <div className="f">
          <label>{t("Probation period")}</label>
          <select value={value.probation_period_months} onChange={e => set("probation_period_months", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("None")}</option>
            {[3, 6, 12].map(m => <option key={m} value={m}>{t("{count} months", { count: m })}</option>)}
          </select>
        </div>
        <div className="f">
          <label>{t("Notice period")}</label>
          <select value={value.notice_period_days} onChange={e => set("notice_period_days", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("None")}</option>
            {[15, 30, 45, 60, 90].map(d => <option key={d} value={d}>{t("{count} days", { count: d })}</option>)}
          </select>
        </div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("POSITION & REPORTING")}</div>
      <div className="g3">
        <div className="f">
          <label>{t("Position")} <span className="tag">{t("FROM ACTION")}</span></label>
          {/* .finput has a fixed height with zero vertical padding — a
              real <input>/<select> centers its text natively, but a plain
              <div> doesn't get that for free, so this text sat at the top
              of the box instead of centered. */}
          <div className="finput auto" style={{ display: "flex", alignItems: "center" }}>{positionTitle}</div>
        </div>
        <div className="f">
          <label>{t("Org unit")} <span className="tag">{t("FROM POSITION")}</span></label>
          <div className="finput auto" style={{ display: "flex", alignItems: "center" }}>{orgUnitName}</div>
        </div>
        <div className="f">
          <label>{t("Grade / band")} <span className="tag">{t("FROM POSITION")}</span></label>
          <div className="finput auto" style={{ display: "flex", alignItems: "center" }}>{grade || "—"}</div>
        </div>
        {!approverSection && (
          <div className="f">
            <label>{t("Reporting manager")}</label>
            <SearchableSelect value={value.reporting_manager_id} onChange={v => set("reporting_manager_id", v)}
              master={{ kind: "employee", list: stateOf("people") }}
              placeholder={t("Auto-assign")} options={people.map(p => ({ value: p.id, label: p.full_name }))} />
          </div>
        )}
        <div className="f">
          <label>{t("Dotted-line manager")}</label>
          <SearchableSelect value={value.dotted_line_manager_id} onChange={v => set("dotted_line_manager_id", v)}
            master={{ kind: "employee", list: stateOf("people") }}
            placeholder={t("None")} options={people.map(p => ({ value: p.id, label: p.full_name }))} />
        </div>
        <div className="f">
          <label>{t("Cost center")} <span className="tag">{t("FROM UNIT")}</span></label>
          <div className="finput auto" style={{ display: "flex", alignItems: "center" }}>{costCenter || "—"}</div>
        </div>
      </div>

      {approverSection && (
        <>
          <div className="divider" />
          <div className="sechead">{t("REPORTING & APPROVALS")}</div>
          {approverSection}
        </>
      )}

      <div className="divider" />
      <div className="sechead">{t("WORK SETUP")}</div>
      <div className="g3">
        <div {...mark("branch")}>
          <label>{t("Company code")} <span className="req">*</span></label>
          <SearchableSelect value={value.branch} onChange={v => set("branch", v)} master={{ kind: "branch", list: stateOf("branches") }}
            placeholder={t("Select")} options={branches.map(b => ({ value: b.branch_name, label: b.branch_name }))} />
          <FieldError message={errors.branch} />
          <div className="hint">{t("The work location is taken from the Company Code's address.")}</div>
        </div>
        <div className="f">
          <label>{t("Work mode")}</label>
          <select value={value.work_mode} onChange={e => set("work_mode", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("Select")}</option>
            {WORK_MODES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </div>
        <div className="f">
          <label>{t("Weekly off")}</label>
          <select value={value.weekly_off_policy} onChange={e => set("weekly_off_policy", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("Company default")}</option>
            {weeklyPolicies.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <MasterDataHint kind="weeklyOffPattern" count={weeklyPolicies.length} list={stateOf("weeklyPolicies")} />
        </div>
        <div className="f">
          <label>{t("Shift")}</label>
          <select value={value.working_hours_policy} onChange={e => set("working_hours_policy", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("Company default")}</option>
            {shiftPolicies.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <MasterDataHint kind="workingHours" count={shiftPolicies.length} list={stateOf("shiftPolicies")} />
        </div>
        <div className="f">
          <label>{t("Pay group")}</label>
          <select value={value.pay_group} onChange={e => set("pay_group", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            {PAY_GROUPS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </div>
        <div className="f">
          <label>{t("Attendance scheme")}</label>
          <select value={value.attendance_scheme} onChange={e => set("attendance_scheme", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            {ATTENDANCE_SCHEMES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
          </select>
        </div>
        <div className="f">
          <label>{t("Leave balances")}</label>
          <div className="finput auto" style={{ display: "flex", alignItems: "center" }}>{t("Automatic")}</div>
          <div className="hint">{t("Credited from the leave policy (Settings > Leave policy) by Company Code, gender and service period.")}</div>
        </div>
      </div>

      <div className="divider" />
      <div className="sechead">{t("COMPENSATION")}</div>
      <div className="g3">
        <div className="f">
          <label>{t("Salary structure")}</label>
          <SearchableSelect value={value.salary_structure} onChange={v => set("salary_structure", v)}
            master={{ kind: "salaryStructure", list: stateOf("structures") }}
            placeholder={t("None yet")} options={structures.map(s => ({ value: s.id, label: s.name }))} />
        </div>
        <div {...mark("annual_ctc")}>
          <label>{t("Annual fixed CTC (₹)")} <span className="tag">{t("HR")}</span></label>
          <input type="number" value={value.annual_ctc} onChange={e => set("annual_ctc", e.target.value)} placeholder={t("e.g. 800000")} className="finput" />
          <FieldError message={errors.annual_ctc} />
        </div>
      </div>

      <SkillsExpertiseSection
        value={value} onChange={skills => onChange({ ...value, ...skills })}
        errors={{ primary_skills: errors.primary_skills, secondary_skills: errors.secondary_skills }}
      />
    </div>
  );
}
