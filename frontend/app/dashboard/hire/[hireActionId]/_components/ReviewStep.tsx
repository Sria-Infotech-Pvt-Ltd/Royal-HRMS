"use client";

import { useFaceVerificationStatus } from "@/hooks/useFaceVerificationStatus";
import type { ProfileForm } from "@/app/onboarding/_types";
import type { EducationEntry } from "@/app/onboarding/_components/EducationChecklist";
import type { ExperienceEntry } from "@/app/onboarding/_components/ExperienceList";
import type { FamilyEntry, NomineeEntry } from "@/app/onboarding/_components/FamilyNominationStep";
import type { AssetEntry } from "@/app/onboarding/_components/AssetsList";
import type { EmploymentDraft } from "./EmploymentStep";
import type { BasicPayDraft } from "./BasicPayStep";
import type { StatutoryDraft } from "./StatutoryAccountsStep";
import { REQUIRED_DOC_LABELS } from "./DocumentsChecklistStep";
import { sharesProblem } from "@/app/onboarding/_components/nominationRules";
import { noticeLabel, probationLabel } from "@/lib/employmentTerms";
import { maritalStatusLabel } from "@/lib/maritalStatus";
import { formatDate, formatDateSlash } from "@/lib/formatDate";
import { useT } from "@/hooks/useI18n";
import { shownHidden } from "@/lib/documentReading";

interface Props {
  reservedEmployeeId: string;
  positionTitle: string;
  orgUnitName: string;
  grade: string;
  effectiveFrom: string;
  firstName: string;
  middleName: string;
  lastName: string;
  form: ProfileForm;
  employment: EmploymentDraft;
  basicPay: BasicPayDraft;
  statutory: StatutoryDraft;
  emergencyContactCount: number;
  panNumber: string;
  aadhaarNumber: string;
  familyEntries: FamilyEntry[];
  nomineeEntries: NomineeEntry[];
  educationEntries: EducationEntry[];
  experienceEntries: ExperienceEntry[];
  assetEntries: AssetEntry[];
  uploadedDocTypes: Set<string>;
  requiredDocTypes: string[];
  onHire: () => void;
  hiring: boolean;
  hireError: string | null;
}

function Row({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  const t = useT();
  return (
    <div className="kv">
      <span>{t(label)}</span>
      <b className={warn ? "warn" : ""}>{value || "—"}</b>
    </div>
  );
}

export default function ReviewStep(props: Props) {
  const t = useT();
  const {
    reservedEmployeeId, positionTitle, orgUnitName, grade, effectiveFrom, firstName, middleName, lastName,
    form, employment, basicPay, statutory, emergencyContactCount, panNumber, aadhaarNumber, familyEntries, nomineeEntries,
    educationEntries, experienceEntries, assetEntries, uploadedDocTypes, requiredDocTypes,
    onHire, hiring, hireError,
  } = props;

  // Org-wide toggle, Attendance Settings -> Face ID Verification. Advisory
  // only, same reasoning as the HR-run onboarding page's own note: face
  // capture is an in-person webcam interaction (HRFaceCaptureModal, via
  // Face ID Registrations), not something this wizard can collect itself —
  // so it can never be a blockingReasons entry, only a reminder here.
  const { isMandatory: faceIdMandatory, registrationMode: faceIdMode, fallbackActive: faceFallbackActive } = useFaceVerificationStatus();

  const missingRequiredDocs = requiredDocTypes.filter(docType => !uploadedDocTypes.has(docType));
  // "Uploaded" used to count every file against the REQUIRED total (11 of 7): required and optional are counted apart.
  const optionalUploadedCount = [...uploadedDocTypes].filter(type => !requiredDocTypes.includes(type)).length;
  // A blank row left in the list is not a qualification / employer: only completed rows are counted.
  const completedEducation = educationEntries.filter(entry => entry.institution?.trim()).length;
  const completedExperience = experienceEntries.filter(entry => entry.employer_name?.trim()).length;
  const nominationProblem = sharesProblem(nomineeEntries);

  // Mirrors HireActionCompleteView's own server-side check (the real gate —
  // this is just so the button reflects it immediately instead of only
  // failing after a round trip). Anything appearing here blocks hiring;
  // this is no longer "can finish later" advisory text.
  const blockingReasons: string[] = [];
  if (!firstName.trim()) blockingReasons.push(t("First name"));
  if (!lastName.trim()) blockingReasons.push(t("Last name"));
  if (!form.date_of_birth) blockingReasons.push(t("Date of birth"));
  if (!form.gender) blockingReasons.push(t("Gender"));
  if (!employment.employment_type) blockingReasons.push(t("Employment type"));
  if (!employment.branch) blockingReasons.push(t("Company code"));
  if (!panNumber.trim()) blockingReasons.push(t("PAN"));
  if (!aadhaarNumber.trim()) blockingReasons.push(t("Aadhaar"));
  if (!statutory.account_holder_name.trim()) blockingReasons.push(t("Account holder name"));
  if (!statutory.account_number.trim()) blockingReasons.push(t("Account number"));
  if (!statutory.ifsc_code.trim()) blockingReasons.push(t("IFSC code"));
  if (statutory.uan_number && statutory.uan_number.length !== 12) blockingReasons.push(t("UAN must be 12 digits"));
  // The shared EducationChecklist component's own copy ("at least one is
  // required before you can submit") was never actually enforced anywhere
  // in this wizard — QA report #39 caught the step passing through empty.
  // Enforcing it here at Review matches what that text already promises.
  if (!educationEntries.some(e => e.institution?.trim())) blockingReasons.push(t("At least one education entry"));
  if (missingRequiredDocs.length) blockingReasons.push(t("{count} required document(s)", { count: missingRequiredDocs.length }));
  if (nominationProblem) blockingReasons.push(nominationProblem.replace(/[.।]$/, ""));   // the list adds its own full stop

  const notPayrollReasons: string[] = [];
  if (!form.father_name?.trim()) notPayrollReasons.push(t("father/mother's name is missing (EPF Form 2)"));

  const fieldsFilled = [
    firstName, lastName, form.date_of_birth, form.gender, employment.employment_type,
    employment.branch, panNumber,
  ].filter(Boolean).length;
  const completeness = Math.round((fieldsFilled / 7) * 100);

  return (
    <div className="mstep on">
      {/* QA report #50 — this used to say "Ready to hire" unconditionally,
          even with 10 blocking items still listed right below it. Now it
          only claims that when it's actually true. */}
      {blockingReasons.length === 0 ? (
        <div className="note info" style={{ marginBottom: 14 }}>
          <b>{t("Ready to hire")}</b>
          {t("The record is created in Onboarding status. Optional details (father/mother's name, non-required documents) can still be finished afterward.")}
        </div>
      ) : (
        <div className="note warn" style={{ marginBottom: 14, borderColor: "var(--error)" }}>
          <b>{t("Not ready to hire — complete these first")}</b>
          {blockingReasons.join(", ")}.
        </div>
      )}

      <div className="kv" style={{ marginBottom: 6 }}>
        <span>{t("Record completeness")}{completeness < 100 ? ` · ${t("Not payroll ready")}` : ""}</span><b>{completeness}%</b>
      </div>
      <div className={`meter${completeness < 100 ? " mid" : ""}`} style={{ marginBottom: 16 }}>
        <i style={{ width: `${completeness}%` }} />
      </div>

      {notPayrollReasons.length > 0 && (
        <div className="note warn" style={{ marginBottom: 16 }}>
          <b>{t("Not payroll ready")}</b>
          {notPayrollReasons.join("; ")} — {t("the record can still be created in Onboarding status.")}
        </div>
      )}

      {faceIdMandatory && (
        <div className="note warn" style={{ marginBottom: 16 }}>
          <b>{t("Face ID after hiring")}</b>
          {faceIdMode === "hr_in_person" && (
            <>{t("Face ID is registered in person by HR. After the hire is created, register it on")}{" "}
              <a href="/dashboard/face-id-registrations" style={{ color: "var(--primary)", fontWeight: 600 }}>{t("Face ID Registrations")}</a>.{" "}
              {t("The new hire cannot register it themselves.")}</>
          )}
          {faceIdMode === "self_service" && <>{t("The new hire registers their own Face ID from their Profile page; it is active immediately.")}</>}
          {faceIdMode === "self_service_hr_approval" && (
            <>{t("The new hire registers their Face ID from their Profile page, and HR approves it on")}{" "}
              <a href="/dashboard/face-id-registrations" style={{ color: "var(--primary)", fontWeight: 600 }}>{t("Face ID Registrations")}</a>.</>
          )}{" "}
          {faceFallbackActive
            ? t("Until then they can still clock in from the office; those punches are flagged for HR.")
            : t("Until it is done they cannot clock in on the web.")}
        </div>
      )}

      {hireError && (
        <div className="flex items-start gap-2 px-3.5 py-2.5 rounded-lg border border-[var(--error-c)] mb-4"
          style={{ background: "var(--error-c)", color: "var(--error)" }}>
          <i className="ti ti-alert-circle text-[14px] mt-0.5 flex-shrink-0" />
          <span className="text-[13px]">{hireError}</span>
        </div>
      )}

      <div className="g2" style={{ marginBottom: 16 }}>
        <div className="rvcard">
          <h4>{t("PERSONAL")}</h4>
          <div className="kvlist">
            <Row label="Legal name" value={[firstName, middleName, lastName].map(part => part.trim()).filter(Boolean).join(" ")} />
            <Row label="Date of birth" value={formatDate(form.date_of_birth)} />
            <Row label="Gender" value={form.gender ? t(form.gender[0].toUpperCase() + form.gender.slice(1)) : ""} />
            <Row label="Marital status" value={t(maritalStatusLabel(form.marital_status))} />
            <Row label="Father/mother" value={form.father_name} />
            <Row label="Current address" value={[form.current_address, form.current_address_line2, form.current_village, form.current_district, form.current_state, form.current_pin_code].filter(Boolean).join(", ")} />
            <Row
              label="Emergency contacts"
              value={emergencyContactCount > 0 ? t("{count} added", { count: emergencyContactCount }) : t("None added")}
              warn={emergencyContactCount < 2}
            />
          </div>
        </div>
        <div className="rvcard">
          <h4>{t("EMPLOYMENT")}</h4>
          <div className="kvlist">
            <Row label="Employee number" value={reservedEmployeeId} />
            <Row label="Position" value={positionTitle} />
            <Row label="Org unit" value={orgUnitName} />
            <Row label="Grade / band" value={grade} />
            <Row label="Employment type" value={employment.employment_type} />
            <Row label="Date of joining" value={formatDateSlash(effectiveFrom)} />
            <Row label="Probation period" value={probationLabel(employment.probation_period_months) || t("None")} />
            <Row label="Notice period after confirmation" value={noticeLabel(employment.notice_period_days) || t("None")} />
            <Row label="Work location" value={employment.work_location || t("From the Company Code address")} />
            <Row label="Annual CTC" value={employment.annual_ctc ? `₹${Number(employment.annual_ctc).toLocaleString("en-IN")}` : ""} />
            <Row label="Primary skills" value={(employment.primary_skills ?? []).join(", ")} />
            <Row label="Secondary skills" value={(employment.secondary_skills ?? []).join(", ")} />
          </div>
        </div>
      </div>

      <div className="rvcard" style={{ marginBottom: 16 }}>
        <h4>{t("STATUTORY & ACCOUNTS")}</h4>
        <div className="g2">
          <div className="kvlist">
            <Row label="PAN" value={shownHidden(panNumber)} warn={!panNumber} />
            <Row label="Aadhaar" value={shownHidden(aadhaarNumber, "XXXX XXXX ")} warn={!aadhaarNumber} />
            <Row label="Bank account" value={shownHidden(statutory.account_number)} />
            <Row label="IFSC / bank" value={statutory.bank_name ? `${"•".repeat(statutory.ifsc_code.length)} · ${statutory.bank_name}` : "•".repeat(statutory.ifsc_code.length)} />
          </div>
          <div className="kvlist">
            <Row label="Tax regime" value={basicPay.tax_regime === "old" ? t("Old Regime") : t("New Regime (115BAC)")} />
          </div>
        </div>
      </div>

      <div className="g2" style={{ marginBottom: 16 }}>
        <div className="rvcard">
          <h4>{t("FAMILY & NOMINATION")}</h4>
          <div className="kvlist">
            <Row label="Family members" value={String(familyEntries.length)} />
            <Row label="Nominees" value={String(nomineeEntries.length)} />
          </div>
        </div>
        <div className="rvcard">
          <h4>{t("EDUCATION & EXPERIENCE")}</h4>
          <div className="kvlist">
            <Row label="Qualifications" value={String(completedEducation)} warn={completedEducation === 0} />
            <Row label="Employers" value={String(completedExperience)} />
          </div>
        </div>
      </div>

      <div className="g2" style={{ marginBottom: 20 }}>
        <div className="rvcard">
          <h4>{t("DOCUMENTS")}</h4>
          <div className="kvlist">
            <Row label="Required uploaded" value={t("{done} of {total}", { done: requiredDocTypes.length - missingRequiredDocs.length, total: requiredDocTypes.length })} />
            {optionalUploadedCount > 0 && <Row label="Optional uploaded" value={String(optionalUploadedCount)} />}
            {missingRequiredDocs.length > 0 && (
              <Row label="Missing required" value={missingRequiredDocs.map(k => t(REQUIRED_DOC_LABELS[k] ?? k)).join(", ")} warn />
            )}
          </div>
        </div>
        <div className="rvcard">
          <h4>{t("ASSETS")}</h4>
          <div className="kvlist">
            <Row label="Assets to issue" value={String(assetEntries.length)} />
          </div>
        </div>
      </div>

      <button
        onClick={onHire}
        disabled={hiring || blockingReasons.length > 0}
        title={blockingReasons.length > 0 ? t("Complete these first: {reasons}", { reasons: blockingReasons.join(", ") }) : undefined}
        className="btn btn-filled"
      >
        {hiring ? t("Hiring…") : t("Hire employee →")}
      </button>
    </div>
  );
}
