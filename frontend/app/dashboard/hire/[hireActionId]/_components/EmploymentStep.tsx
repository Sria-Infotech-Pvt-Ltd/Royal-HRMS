"use client";

import FieldError from "@/components/shared/FieldError";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";
import { useEffect, useState, type ReactNode } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { rowsOf } from "@/lib/listResponse";
import SearchableSelect from "@/components/SearchableSelect";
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

// In-memory cache for this step's 7 lookup calls (roles, branches, people,
// weekly-off/shift/salary-structure/leave policies) — previously these
// reloaded from scratch every single time the Employment step was
// opened/reopened within the same Hire wizard session, with no caching at
// all (QA #67). Module-level so it survives this component unmounting when
// the wizard moves to another step and remounting when the user comes back,
// but not a page reload — matches "within the wizard session", not a
// permanent cross-session cache. Mirrors the same short-TTL, session-scoped
// cache added to the shared useFetch hook for the same reason.
const EMPLOYMENT_LOOKUPS_CACHE_TTL_MS = 5 * 60 * 1000;
let employmentLookupsCache: { data: EmploymentLookups; expiresAt: number } | null = null;

interface SalaryStructureOption { id: string; name: string; is_default?: boolean; is_active?: boolean }

interface EmploymentLookups {
  branches: { id: number; branch_name: string }[];
  people: { id: string; full_name: string; employee_id: string }[];
  weeklyPolicies: { id: string; name: string }[];
  shiftPolicies: { id: string; name: string }[];
  structures: SalaryStructureOption[];
}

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
  const [branches, setBranches] = useState<{ id: number; branch_name: string }[]>([]);
  const [people, setPeople] = useState<{ id: string; full_name: string; employee_id: string }[]>([]);
  const [weeklyPolicies, setWeeklyPolicies] = useState<{ id: string; name: string }[]>([]);
  const [shiftPolicies, setShiftPolicies] = useState<{ id: string; name: string }[]>([]);
  const [structures, setStructures] = useState<SalaryStructureOption[]>([]);

  useEffect(() => {
    if (employmentLookupsCache && employmentLookupsCache.expiresAt > Date.now()) {
      const c = employmentLookupsCache.data;
      setBranches(c.branches);
      setPeople(c.people);
      setWeeklyPolicies(c.weeklyPolicies);
      setShiftPolicies(c.shiftPolicies);
      setStructures(c.structures);
      return;
    }

    Promise.allSettled([
      clientApi.get<{ data: { results: typeof branches } }>(API.employees.branches, { params: { page_size: 100 } }),
      clientApi.get<{ data: { results: typeof people } }>(API.employees.list, { params: { page_size: 200 } }),
      clientApi.get<{ data: { results: typeof weeklyPolicies } }>(API.attendance.weeklyDayPolicies, { params: { page_size: 100 } }),
      clientApi.get<{ data: { results: typeof shiftPolicies } }>(API.attendance.workingHoursPolicies, { params: { page_size: 100 } }),
      clientApi.get<{ data: unknown }>(API.payroll.structures),
    ]).then(([b, p, w, s, st]) => {
      const resolved: EmploymentLookups = {
        branches:       b.status === "fulfilled" ? (b.value.data.data.results ?? []) : [],
        people:         p.status === "fulfilled" ? (p.value.data.data.results ?? []) : [],
        weeklyPolicies: w.status === "fulfilled" ? (w.value.data.data.results ?? []) : [],
        shiftPolicies:  s.status === "fulfilled" ? (s.value.data.data.results ?? []) : [],
        // /payroll/structures/ answers with a plain list (same source as Salary Setup); only active structures are offered
        structures:     st.status === "fulfilled" ? rowsOf<SalaryStructureOption>(st.value.data.data).filter(s => s.is_active !== false) : [],
      };
      setBranches(resolved.branches);
      setPeople(resolved.people);
      setWeeklyPolicies(resolved.weeklyPolicies);
      setShiftPolicies(resolved.shiftPolicies);
      setStructures(resolved.structures);

      // Only cache when every lookup actually succeeded — caching a
      // partial/failed result would keep serving empty dropdowns for the
      // next 5 minutes even after a transient failure (e.g. QA #66's
      // intermittent 503) has cleared up.
      const allFulfilled = [b, p, w, s, st].every(x => x.status === "fulfilled");
      if (allFulfilled) {
        employmentLookupsCache = {
          data: resolved,
          expiresAt: Date.now() + EMPLOYMENT_LOOKUPS_CACHE_TTL_MS,
        };
      }
    });
  }, []);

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
              placeholder={t("Auto-assign")} options={people.map(p => ({ value: p.id, label: p.full_name }))} />
          </div>
        )}
        <div className="f">
          <label>{t("Dotted-line manager")}</label>
          <SearchableSelect value={value.dotted_line_manager_id} onChange={v => set("dotted_line_manager_id", v)}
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
          <SearchableSelect value={value.branch} onChange={v => set("branch", v)}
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
        </div>
        <div className="f">
          <label>{t("Shift")}</label>
          <select value={value.working_hours_policy} onChange={e => set("working_hours_policy", e.target.value)} className="finput" style={{ cursor: "pointer" }}>
            <option value="">{t("Company default")}</option>
            {shiftPolicies.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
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
