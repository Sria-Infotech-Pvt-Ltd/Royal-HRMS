"use client";

// Every real field/section EmployeeDrawer.tsx renders, extracted so it can
// be shown inline on a page (ESS "My Profile") as well as inside the
// slide-in drawer (Admin Employee Directory) — same data-fetching, same
// fields, just without the drawer's own overlay/header/footer chrome.

import { useEffect, useState } from "react";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { useSkillNeeds } from "@/hooks/useSkillNeeds";
import { usePermission } from "@/hooks/usePermission";
import { noticeSummaryLabel, probationLabel, type NoticeSummary } from "@/lib/employmentTerms";
import { formatDate, formatDateSlash } from "@/lib/formatDate";
import { directoryStatusLabel, fullName, reportingManagerDisplay, statusBadgeLabel, type Employee } from "../_data";
import type { EmployeeSalaryConfig } from "@/types/payroll";
import { SectionCard, Row, ageYears, titleCase, STATUS_CHIP } from "./EmployeeDrawerParts";
import EmployeeDrawerLeaveCard from "./EmployeeDrawerLeaveCard";
import EmployeeDrawerActions from "./EmployeeDrawerActions";
import AccountStatusValue from "./AccountStatusValue";
import EmployeeSkillsSection from "./EmployeeSkillsSection";
import ActionHistorySection, { type ActionHistoryRow } from "./ActionHistorySection";
import ConfirmationSection from "./ConfirmationSection";
import CorrectNameButton from "./CorrectNameButton";
import type { SkillsEditor } from "@/hooks/useSkillsEditor";
import type { AccountAccessDetails } from "@/types/accountAccess";
import ApprovalAssignmentsSection from "./ApprovalAssignmentsSection";
import EditEmployeeIdControl from "./EditEmployeeIdControl";
import EditJoiningDateControl from "./EditJoiningDateControl";
import type { PersonnelActionRequest } from "@/types/personnelAction";
import EmployeeDrawerAuditTrail, { type AuditTrailRow } from "./EmployeeDrawerAuditTrail";
import WorkStatusPanel from "@/components/work-status/WorkStatusPanel";
import TimeManagementSection from "./TimeManagementSection";
import PositionHistorySection from "@/components/positionChange/PositionHistorySection";

interface RevealedFields {
  pan_number?:         string;
  aadhaar_number?:     string;
  passport_number?:    string;
  account_number?:     string;
  ifsc_code?:          string;
  name_as_per_aadhar?: string;
  uan_number?:         string;
}

interface EmployeeDetailSensitive {
  employee_id?: string;
  employee_type?: string;
  /** The name in its three parts, as the edit form and the hire wizard show it. */
  first_name?: string;
  middle_name?: string;
  last_name?: string;
  email?: string;
  phone?: string;
  designation?: string;
  date_of_joining?: string;
  onboarding_status?: string;
  probation_period_months?: number | null;
  notice?: NoticeSummary;
  work_email?: string;
  work_location?: string;
  org_unit_name?: string | null;
  org_unit_parent_name?: string | null;
  profile?: {
    date_of_birth?:  string;
    gender?:         string;
    blood_group?:    string;
    marital_status?: string;
    nationality?:    string;
    current_address?: string;
    current_village?: string;
    current_district?: string;
    current_state?:   string;
    current_pin_code?: string;
    emergency_name?:         string;
    emergency_relationship?: string;
    emergency_phone?:        string;
    emergency_email?:        string;
    pan_masked?:            string;
    aadhaar_masked?:        string;
    passport_masked?:       string;
    account_number_masked?: string;
    ifsc_code_masked?:      string;
    account_type?:          string;
    bank_branch_name?:      string;
    uan_masked?:            string;
    esi_number?:            string;
    name_as_per_aadhar?:    string;
    personal_email?: string;
    bank_change_status?: string;
  };
  reporting_manager?: { name: string | null } | null;
  position_grade?: string | null;
  uuid?: string;
  /** Skills & Expertise (Employment & Assignment). */
  primary_skills?: string[];
  secondary_skills?: string[];
  /** Present only for someone who may manage accounts: whether they may act on this employee, and the disable record. */
  can_manage_account?: boolean;
  account_access_details?: AccountAccessDetails;
}

interface Props {
  employee: Employee;
  /** "self" hides admin-only reveal-sensitive controls and shows the Leave card. */
  mode?: "admin" | "self";
  /** Called after an inline correction here (the date of joining) saves, so the list behind refreshes. */
  onChanged?: () => void;
  /** The server knows this employee under another ID than the one the panel was opened with: they were confirmed in the meantime. */
  onRenumbered?: (now: Pick<Employee, "id" | "code" | "employeeType">) => void;
  /** Editing of the skills section; the panel holds it because its footer has Cancel and Save Changes. */
  skillsEditor: SkillsEditor;
}

export default function EmployeeFullRecordBody({ employee, mode = "admin", onChanged, onRenumbered, skillsEditor }: Props) {
  const t = useT();
  const isAdmin = mode === "admin";
  const isSelf  = mode === "self";
  const canViewPayrollPerm = usePermission("payroll.view");
  const canViewSensitive   = usePermission("employees.view_sensitive");
  const canViewLeave       = usePermission("leave.view");
  const canViewApprovers   = usePermission("employees.view");   // HR-only section; the server also checks scope and edit rights
  const canViewPayroll = isAdmin ? canViewPayrollPerm : true;

  const hasEmployeeId = !!employee.id;

  const { data: salaryHistory, status: salaryStatus, refetch: refetchSalary } = useFetch<EmployeeSalaryConfig[]>(
    hasEmployeeId && canViewPayroll ? API.payroll.employeeSalaryHistory(employee.id) : null,
  );
  const currentSalary = (salaryHistory ?? []).find(s => s.is_active) ?? null;

  const { data: detail, loading: detailLoading, refetch: refetchDetail } = useFetch<EmployeeDetailSensitive>(hasEmployeeId ? API.employees.detail(employee.id) : null);
  const skillNeeds = useSkillNeeds(detail?.uuid ?? "");
  const { data: actionHistory, refetch: refetchHistory } = useFetch<ActionHistoryRow[]>(hasEmployeeId ? API.employees.actionHistory(employee.id) : null);
  // Requests raised for this employee that have not (yet) taken effect — shown in
  // Action history with their approval state, as the reference does.
  const { data: requestsPage, refetch: refetchRequests } = useFetch<{ results: PersonnelActionRequest[] }>(
    hasEmployeeId && isAdmin ? API.employees.actionRequests(employee.id) : null,
  );
  const openRequests = (requestsPage?.results ?? []).filter(r => r.status === "pending" || r.status === "failed" || r.status === "rejected").slice(0, 5);
  const { data: auditTrail, status: auditStatus, loading: auditLoading, refetch: refetchAuditTrail } = useFetch<AuditTrailRow[]>(hasEmployeeId ? API.employees.auditTrail(employee.id) : null);
  const currentId = detail?.employee_id;
  useEffect(() => {
    if (isAdmin && currentId && currentId !== employee.code) onRenumbered?.({ id: currentId, code: currentId, employeeType: detail?.employee_type ?? employee.employeeType });
  }, [isAdmin, currentId, detail?.employee_type, employee.code, employee.employeeType, onRenumbered]);
  const p = detail?.profile;
  // The record itself, not the directory row this panel was opened from, so a change shows as soon as it is saved.
  const position = detail?.designation || employee.designation;
  const joined = detail?.date_of_joining || employee.dateOfJoining;
  const isOnboarded = detail?.onboarding_status === undefined || detail.onboarding_status === "complete";   // fixed until known
  const directoryStatus = directoryStatusLabel(employee);
  const statusBadge = statusBadgeLabel(employee);   // "Disabled" while the account is disabled; employment is unchanged

  const [revealed, setRevealed]   = useState<RevealedFields | null>(null);
  const [revealing, setRevealing] = useState(false);
  const [revealErr, setRevealErr] = useState<string | null>(null);
  const [bankDeciding, setBankDeciding] = useState(false);
  const [changes, setChanges] = useState(0);   // counts saved actions, so the confirmation card is read again
  const [bankDecideErr, setBankDecideErr] = useState<string | null>(null);

  async function decideBankChange(decision: "approve" | "reject") {
    setBankDeciding(true);
    setBankDecideErr(null);
    try {
      await clientApi.post(API.employees.bankChangeReview(employee.id, decision));
      await refetchDetail();
    } catch (err: unknown) {
      setBankDecideErr((err as { message?: string })?.message ?? t("Failed to record decision."));
    } finally {
      setBankDeciding(false);
    }
  }

  async function handleReveal() {
    setRevealing(true);
    setRevealErr(null);
    try {
      const { data } = await clientApi.post<{ data: RevealedFields }>(
        API.employees.revealSensitive(employee.id),
        { fields: ["pan_number", "aadhaar_number", "passport_number", "account_number", "ifsc_code", "name_as_per_aadhar", "uan_number"] },
      );
      setRevealed(data.data ?? {});
      // The server logs a sensitive_reveal AuditLog row on every successful
      // reveal -- without this, that entry never shows up in the drawer's
      // Audit Trail until the whole page/drawer is reloaded.
      refetchAuditTrail();
    } catch (err: unknown) {
      setRevealErr((err as { message?: string })?.message ?? t("Could not reveal these fields."));
    } finally {
      setRevealing(false);
    }
  }

  const addressLine = [p?.current_address, p?.current_village || p?.current_district, p?.current_state].filter(Boolean).join(", ");
  const currentAddress = addressLine && p?.current_pin_code ? `${addressLine} – ${p.current_pin_code}` : addressLine;
  const orgUnitName   = detail?.org_unit_name || employee.orgUnitName || employee.department;
  const orgUnitParent = detail?.org_unit_parent_name || employee.orgUnitParentName;
  const departmentValue = orgUnitParent ? `${orgUnitName} › ${orgUnitParent}` : orgUnitName;

  const dobValue = p?.date_of_birth
    ? `${formatDate(p.date_of_birth)}${ageYears(p.date_of_birth) !== null ? ` · ${t("{count} yrs", { count: ageYears(p.date_of_birth) ?? 0 })}` : ""}`
    : undefined;
  // Show the account number masked until it is explicitly revealed (the card is titled "Masked").
  const accountValue = revealed?.account_number || p?.account_number_masked;
  const ifscValue     = revealed?.ifsc_code     || p?.ifsc_code_masked;
  const payScale = detail?.position_grade
    ? `${detail.position_grade} / ${String(salaryHistory?.length ?? 1).padStart(2, "0")}`
    : undefined;

  return (
    <div className="emp-record">
      {!hasEmployeeId && (
        <div className="alert alert-info mb-16">
          <i className="ti ti-info-circle" /> {t("This account has no employee record on file (no employee number assigned), so employment, pay, statutory, and history details below are unavailable. This is expected for an admin/system login that was never onboarded as an employee — sign in as an onboarded employee to see a full record.")}
        </div>
      )}

      <div className="emp-record-grid">
        <SectionCard title={t("Personal Details")}>
          <Row label={t("Full legal name")} valueNode={
            <>
              {[detail?.first_name, detail?.middle_name, detail?.last_name].filter(Boolean).join(" ") || fullName(employee)}
              {isAdmin && isOnboarded && detail && (
                <> <CorrectNameButton employeeCode={employee.code} onCorrected={() => { refetchDetail(); refetchAuditTrail(); onChanged?.(); }}
                  name={{ first_name: detail.first_name ?? "", middle_name: detail.middle_name ?? "", last_name: detail.last_name ?? "" }} /></>
              )}
            </>
          } />
          <Row label={t("Date of birth")} value={dobValue} />
          <Row label={t("Gender")} value={titleCase(p?.gender)} />
          <Row label={t("Blood group")} value={p?.blood_group} />
          <Row label={t("Nationality")} value={p?.nationality} />
          <Row label={t("Marital status")} value={titleCase(p?.marital_status)} />
        </SectionCard>

        <SectionCard title={t("Employment & Assignment")}>
          <Row
            label={t("Employee number")}
            valueNode={isAdmin ? <EditEmployeeIdControl employeeId={employee.code} isLocked={isOnboarded} /> : (employee.code || "—")}
          />
          <Row label={t("Position")} value={position} />
          <Row label={t("Department")} value={departmentValue} />
          <Row label={t("Work location")} value={detail?.work_location || employee.location} />
          <Row
            label={t("Date of joining")}
            valueNode={isAdmin ? (
              <EditJoiningDateControl
                employeeCode={employee.code}
                dateOfJoining={joined ?? ""}
                isLocked={isOnboarded}
                onSaved={() => { refetchDetail(); refetchAuditTrail(); onChanged?.(); }}
              />
            ) : formatDateSlash(joined)}
          />
          <Row label={t("Probation period")} value={probationLabel(detail?.probation_period_months)} />
          <Row label={t("Notice period")} value={noticeSummaryLabel(detail?.notice)} />
          <Row label={t("Reporting manager")} value={reportingManagerDisplay(detail?.reporting_manager?.name || employee.reportingManagerName, employee.noManagerByDesign)} />
          <Row
            label={t("Status")}
            valueNode={<><span className={`chip ${STATUS_CHIP[statusBadge] ?? ""}`}>{t(statusBadge)}</span>{directoryStatus === "Active" && employee.employmentStatus === "probation" && <span style={{ marginLeft: 8, fontSize: 11, fontWeight: 500, color: "var(--muted)" }}>{t("On probation")}</span>}</>}
          />
          <Row label={t("Account status")} valueNode={<AccountStatusValue loginDisabled={employee.loginDisabled} details={detail?.account_access_details} />} />
        </SectionCard>

        <EmployeeSkillsSection
          employeeUuid={detail?.uuid ?? ""} isLoading={!detail && detailLoading} canEdit={skillNeeds.canEdit} editor={skillsEditor}
          skills={{ primary_skills: detail?.primary_skills ?? [], secondary_skills: detail?.secondary_skills ?? [] }}
          onSaved={() => { refetchDetail(); refetchAuditTrail(); skillNeeds.refresh(); onChanged?.(); }} needs={skillNeeds.needs}
        />

        {hasEmployeeId && !isSelf && (
          <ConfirmationSection
            key={`${employee.code}-${changes}`} employeeCode={employee.code}
            onConfirmed={() => { refetchDetail(); refetchSalary(); refetchAuditTrail(); onChanged?.(); }}
          />
        )}

        {canViewApprovers && employee.code && (
          <ApprovalAssignmentsSection employeeCode={employee.code} position={position} department={departmentValue ?? ""}
            onSaved={() => { refetchDetail(); refetchRequests(); refetchAuditTrail(); onChanged?.(); }} />
        )}

        {isAdmin && hasEmployeeId && !isSelf && (
          <TimeManagementSection key={employee.code} employeeCode={employee.code} onChanged={() => { setChanges(count => count + 1); refetchAuditTrail(); }} />
        )}

        <SectionCard title={t("Contact & Address")}>
          <Row label={t("Login ID")} value={detail?.email || employee.email} />
          <Row label={t("Personal email")} value={p?.personal_email} />
          <Row label={t("Work email")} value={detail?.work_email} />
          <Row label={t("Mobile number")} value={detail?.phone || employee.phone} />
          <Row label={t("Current address")} value={currentAddress} />
        </SectionCard>

        <SectionCard title={t("Emergency Contact")}>
          <Row label={t("Name")} value={p?.emergency_name} />
          <Row label={t("Relationship")} value={p?.emergency_relationship} />
          <Row label={t("Phone")} value={p?.emergency_phone} />
          <Row label={t("Email")} value={p?.emergency_email} />
        </SectionCard>

        <SectionCard title={t("Basic Pay")}>
          {!canViewPayroll || salaryStatus === 403 ? (
            <Row label={t("Visibility")} value={t("Permission required")} />
          ) : currentSalary ? (
            <>
              <Row label={t("Annual fixed CTC")} value={`₹${Number(currentSalary.annual_ctc).toLocaleString("en-IN")}`} />
              <Row label={t("Pay scale")} value={payScale} />
              <Row label={t("Valid from")} value={t("{date} → 31/12/9999", { date: formatDateSlash(currentSalary.effective_from) })} />
            </>
          ) : (
            <Row label={t("Annual fixed CTC")} value={t("No CTC on file yet.")} />
          )}
        </SectionCard>

        <SectionCard title={t("Government IDs & Bank · Masked")}>
          {revealErr && <div className="alert alert-error mb-8" style={{ fontSize: 12 }}>{revealErr}</div>}
          {isAdmin && !canViewSensitive ? (
            <>
              <Row label={t("PAN")} value={t("Permission required")} />
              <Row label={t("Aadhaar")} value={t("Permission required")} />
              <Row label={t("Bank account")} value={t("Permission required")} />
            </>
          ) : (
            <>
              <Row mono label={t("PAN")} value={revealed?.pan_number || p?.pan_masked} />
              <Row mono label={t("Aadhaar")} value={revealed?.aadhaar_number || p?.aadhaar_masked} />
              <Row mono label={t("Passport")} value={revealed?.passport_number || p?.passport_masked} />
              <Row label={t("Name as per Aadhaar")} value={revealed?.name_as_per_aadhar || p?.name_as_per_aadhar} />
              <Row mono label={t("Bank account")} value={accountValue} />
              <Row mono label={t("IFSC")} value={ifscValue} />
              <Row label={t("Account type")} value={p?.account_type ? titleCase(p.account_type) : undefined} />
              <Row label={t("Bank branch")} value={p?.bank_branch_name} />
              <Row mono label={t("UAN")} value={revealed?.uan_number || p?.uan_masked} />
              <Row mono label={t("ESI number")} value={p?.esi_number} />
            </>
          )}
          {isAdmin && p?.bank_change_status === "pending" && (
            <div style={{
              marginTop: 8, padding: "0.75rem", borderRadius: 10,
              background: "var(--warn-bg)", color: "var(--warn)", fontSize: 12,
            }}>
              <div style={{ marginBottom: 8 }}>
                {t("This employee submitted a bank detail change awaiting your review — their previous details remain active for payroll until you decide.")}
              </div>
              {bankDecideErr && <div style={{ color: "var(--crit)", marginBottom: 8 }}>{bankDecideErr}</div>}
              <div style={{ display: "flex", gap: 8 }}>
                <button className="rvbtn pri" disabled={bankDeciding} onClick={() => decideBankChange("approve")}>
                  {bankDeciding ? <i className="ti ti-loader-2 animate-spin" /> : <i className="ti ti-check" />} {t("Approve")}
                </button>
                <button className="rvbtn" disabled={bankDeciding} onClick={() => decideBankChange("reject")}>
                  <i className="ti ti-x" /> {t("Reject")}
                </button>
              </div>
            </div>
          )}
        </SectionCard>
      </div>

      <ActionHistorySection employeeCode={employee.code} rows={actionHistory} openRequests={openRequests}
        onCancelled={() => { refetchHistory(); refetchAuditTrail(); }} />

      {hasEmployeeId && <PositionHistorySection employeeCode={employee.id} />}

      {(isSelf || (isAdmin && canViewSensitive)) && (
        <SectionCard title={t("Sensitive Data Control")} list={false}>
          {revealErr && <div className="alert alert-error mb-8" style={{ fontSize: 12 }}>{revealErr}</div>}
          {!revealed ? (
            <button className="rvbtn" disabled={revealing} onClick={handleReveal}>
              {revealing && <i className="ti ti-loader-2 animate-spin" />} {t("Reveal full values")}
            </button>
          ) : (
            <p className="hint">{t("Full values are now shown in the Government IDs & Bank card above.")}</p>
          )}
          <div className="hint" style={{ marginTop: 7 }}>{t("Every reveal is written to the audit log under the DPDP Act 2023.")}</div>
        </SectionCard>
      )}

      <SectionCard title={t("Consent & Retention")}>
        <Row label={t("Consent captured")} value={t("Captured digitally · {date}", { date: formatDateSlash(employee.dateOfJoining) })} />
        <Row label={t("Purposes")} value={t("Payroll, statutory filing, benefits, workplace administration")} />
        <Row label={t("Retention")} value={t("8 years after exit — Income Tax and EPF record-keeping")} />
        <Row label={t("Erasure")} value={t("Non-statutory fields erasable on request; statutory records cannot be deleted early")} />
      </SectionCard>

      <EmployeeDrawerAuditTrail rows={auditTrail ?? null} forbidden={auditStatus === 403} loading={auditLoading} />

      {isAdmin && hasEmployeeId && <WorkStatusPanel employeeId={employee.id} />}

      {isSelf && <EmployeeDrawerLeaveCard />}
      {isAdmin && hasEmployeeId && canViewLeave && <EmployeeDrawerLeaveCard key={`leave-${changes}`} employeeCode={employee.id} />}

      {isAdmin && hasEmployeeId && (
        <EmployeeDrawerActions
          employee={employee}
          isExited={!employee.id || employee.status === "inactive"}
          canManageAccount={detail?.can_manage_account === true}
          isLoginDisabled={detail?.account_access_details?.login_disabled ?? employee.loginDisabled === true}
          onChanged={() => { setChanges(count => count + 1); refetchRequests(); refetchHistory(); refetchDetail(); refetchSalary(); refetchAuditTrail(); onChanged?.(); }}
        />
      )}
    </div>
  );
}
