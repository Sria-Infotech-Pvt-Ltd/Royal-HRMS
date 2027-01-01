// What "Edit full record" holds, how the server's answer becomes that form, and which fields a save sends. No React and no network.
//
// Only fields that differ from the loaded record are sent. Sending everything (as this form used to) put back values it had not
// loaded, for example "ESI covered: No" for somebody who is covered.

import type { NoticeSummary } from "@/lib/employmentTerms";
import { matchEmploymentType } from "@/lib/employmentType";
import type { AssetEntry } from "@/app/onboarding/_components/AssetsList";
import type { EducationEntry } from "@/app/onboarding/_components/EducationChecklist";
import type { ExperienceEntry } from "@/app/onboarding/_components/ExperienceList";
import type { FamilyEntry, NomineeEntry } from "@/app/onboarding/_components/familyNominationTypes";
import type { AddressFormFields } from "../../hire/[hireActionId]/_components/AddressFields";
import type { EmergencyContactEntry } from "../../hire/[hireActionId]/_components/EmergencyContactsList";
import { EMPTY_EMPLOYMENT, type EmploymentDraft } from "../../hire/[hireActionId]/_components/EmploymentStep";
import { EMPTY_STATUTORY, type StatutoryDraft } from "../../hire/[hireActionId]/_components/StatutoryAccountsStep";
import type { ApiEmployee, ApiProfile } from "../[id]/_apiMapping";

/** Drafts of an older version are put back with care (editRecordDraft.ts): the first did not load every field, and until the third the
 * "personal email" was the Login ID. */
export const EDIT_FORM_VERSION = 3;

export interface PersonalIdentityDraft {
  salutation: string; firstName: string; middleName: string; lastName: string; displayName: string;
  dateOfBirth: string; gender: string; bloodGroup: string; maritalStatus: string; nationality: string; placeOfBirth: string;
  fatherName: string; motherName: string; languagesKnown: string; speciallyAbled: string; internationalWorker: string;
  /** Three separate addresses: what they sign in with, their own, and the company's. */
  loginEmail: string; personalEmail: string; workEmail: string; mobileNumber: string;
}

export interface EditRecordForm {
  version: number;
  personal: PersonalIdentityDraft;
  address: AddressFormFields;
  emergencyContacts: EmergencyContactEntry[];
  employment: EmploymentDraft;
  statutory: StatutoryDraft;
  familyEntries: FamilyEntry[];
  nomineeEntries: NomineeEntry[];
  educationEntries: EducationEntry[];
  experienceEntries: ExperienceEntry[];
  coreSkills: string;
  certifications: string;
  assetEntries: AssetEntry[];
}

/** The parts of the employee answer only this form uses. */
export interface EditableEmployee extends Omit<ApiEmployee, "profile"> {
  middle_name?: string; work_email?: string; notice?: NoticeSummary; employee_type?: string; work_location?: string; work_mode?: string;
  probation_period_months?: number | null; notice_period_days?: number | null;
  primary_skills?: string[]; secondary_skills?: string[]; core_skills?: string; certifications?: string;
  attendance_scheme?: string; weekly_off_policy?: string; weekly_off_policy_name?: string; can_change_weekly_off?: boolean;
  org_unit_name?: string | null;
  profile?: EditableProfile;
}

export type EditableProfile = ApiProfile & {
  pf_covered?: boolean; esi_covered?: boolean; is_disabled?: boolean; is_international_worker?: boolean;
  passport_expiry?: string; passport_issue_date?: string; passport_place_of_issue?: string; passport_country_of_issue?: string;
};

let tempId = 0;
/** An id for a row that is not stored yet. The time keeps it apart from the rows of a draft saved in an earlier session. */
export const nextTempId = (): string => `temp-${Date.now().toString(36)}-${++tempId}`;

const yesNo = (value: boolean | undefined): string => (value ? "yes" : "no");
const textOf = (value: number | null | undefined): string => (value === null || value === undefined ? "" : String(value));

function personalOf(record: EditableEmployee, profile: NonNullable<EditableEmployee["profile"]>): PersonalIdentityDraft {
  return {
    salutation: profile.salutation ?? "", firstName: record.first_name ?? "", middleName: record.middle_name ?? "", lastName: record.last_name ?? "",
    displayName: profile.display_name || record.full_name || "",
    dateOfBirth: profile.date_of_birth ?? "", gender: profile.gender ?? "", bloodGroup: profile.blood_group ?? "",
    maritalStatus: (profile.marital_status ?? "").toLowerCase(), nationality: profile.nationality ?? "", placeOfBirth: profile.place_of_birth ?? "",
    fatherName: profile.father_name ?? "", motherName: profile.mother_name ?? "", languagesKnown: profile.languages_known ?? "",
    speciallyAbled: yesNo(profile.is_disabled), internationalWorker: yesNo(profile.is_international_worker),
    loginEmail: record.email ?? "", personalEmail: profile.personal_email ?? "", workEmail: record.work_email ?? "", mobileNumber: record.phone ?? "",
  };
}

function addressOf(profile: ApiProfile): AddressFormFields {
  return {
    current_address: profile.current_address ?? "", current_address_line2: profile.current_address_line2 ?? "",
    current_village: profile.current_village ?? "", current_district: profile.current_district ?? "",
    current_state: profile.current_state ?? "", current_pin_code: profile.current_pin_code ?? "",
    permanent_address: profile.permanent_address ?? "", permanent_address_line2: profile.permanent_address_line2 ?? "",
    permanent_village: profile.permanent_village ?? "", permanent_district: profile.permanent_district ?? "",
    permanent_state: profile.permanent_state ?? "", permanent_pin_code: profile.permanent_pin_code ?? "",
    permanent_same_as_current: String(profile.permanent_same_as_current ?? false),
  };
}

function employmentOf(record: EditableEmployee): EmploymentDraft {
  return {
    ...EMPTY_EMPLOYMENT,
    employment_type: record.employee_type ? matchEmploymentType(record.employee_type) : "",
    date_of_joining: record.date_of_joining ?? "", branch: record.branch ?? "",
    dotted_line_manager_id: record.dotted_line_manager?.uuid ?? "",
    work_location: record.work_location ?? "", work_mode: record.work_mode ?? "",
    probation_period_months: textOf(record.probation_period_months), notice_period_days: textOf(record.notice_period_days),
    attendance_scheme: record.attendance_scheme || EMPTY_EMPLOYMENT.attendance_scheme, weekly_off_policy: record.weekly_off_policy ?? "",
    primary_skills: record.primary_skills ?? [], secondary_skills: record.secondary_skills ?? [],
  };
}

/** PAN, Aadhaar, UAN, passport and account numbers never come back in full: blank here means "keep what is on file". */
export function statutoryOf(profile: NonNullable<EditableEmployee["profile"]>): StatutoryDraft {
  return {
    ...EMPTY_STATUTORY,
    name_as_per_aadhar: profile.name_as_per_aadhar ?? "", esi_number: profile.esi_number ?? "",
    pf_covered: String(profile.pf_covered ?? true), esi_covered: String(profile.esi_covered ?? false),
    passport_expiry: profile.passport_expiry ?? "", passport_issue_date: profile.passport_issue_date ?? "",
    passport_place_of_issue: profile.passport_place_of_issue ?? "", passport_country_of_issue: profile.passport_country_of_issue ?? "",
    account_holder_name: profile.account_holder_name ?? "", account_type: profile.account_type || EMPTY_STATUTORY.account_type,
    bank_name: profile.bank_name ?? "", bank_branch_address: profile.bank_branch_name ?? "",
  };
}

/** The form for this employee, before the lists (family, education, assets) and the pay are added to it. */
export function formFromEmployee(record: EditableEmployee): EditRecordForm {
  const profile = record.profile ?? {};
  const contact: EmergencyContactEntry = {
    id: "primary", name: profile.emergency_name ?? "", relationship: profile.emergency_relationship ?? "",
    phone: profile.emergency_phone ?? "", alternate_phone: "", email: profile.emergency_email ?? "", address: "", is_primary: true,
  };
  return {
    version: EDIT_FORM_VERSION, personal: personalOf(record, profile), address: addressOf(profile), emergencyContacts: [contact],
    employment: employmentOf(record), statutory: statutoryOf(profile),
    familyEntries: [], nomineeEntries: [], educationEntries: [], experienceEntries: [], assetEntries: [],
    coreSkills: record.core_skills ?? "", certifications: record.certifications ?? "",
  };
}

/** After a change made in its own form (a name correction): the new details in a form that keeps everything typed into it. */
export function withFixedDetails(form: EditRecordForm, record: EditableEmployee, before: EditableEmployee | null): EditRecordForm {
  const { personal, employment } = formFromEmployee(record);
  const { firstName, middleName, lastName, displayName } = personal;
  const isDisplayNameTyped = before !== null && form.personal.displayName !== formFromEmployee(before).personal.displayName;
  return {
    ...form,
    personal: { ...form.personal, firstName, middleName, lastName, displayName: isDisplayNameTyped ? form.personal.displayName : displayName },
    employment: { ...form.employment, employment_type: employment.employment_type, branch: employment.branch, work_location: employment.work_location },
  };
}

export const parentName = (form: EditRecordForm, relationship: "father" | "mother", onFile: string): string =>
  form.familyEntries.find(entry => entry.relationship === relationship)?.name || onFile;

/** The parents' names on the record follow the family list; without a parent in it, the name on record stays. */
const parentNames = (form: EditRecordForm) => ({
  father_name: parentName(form, "father", form.personal.fatherName), mother_name: parentName(form, "mother", form.personal.motherName),
});

/** Every stored field this form may change, by the server's name. The name, employment type and Company Code change in their own forms. */
function employeeFields(form: EditRecordForm): Record<string, unknown> {
  const { personal, employment, statutory, emergencyContacts } = form;
  const contact = emergencyContacts.find(entry => entry.is_primary) ?? emergencyContacts[0];
  return {
    dotted_line_manager_id: employment.dotted_line_manager_id || "",
    work_mode: employment.work_mode, attendance_scheme: employment.attendance_scheme, weekly_off_policy: employment.weekly_off_policy,
    probation_period_months: employment.probation_period_months || null, notice_period_days: employment.notice_period_days || null,
    salutation: personal.salutation, display_name: personal.displayName, nationality: personal.nationality, place_of_birth: personal.placeOfBirth,
    date_of_birth: personal.dateOfBirth || null, gender: personal.gender, marital_status: personal.maritalStatus, blood_group: personal.bloodGroup,
    father_name: personal.fatherName, mother_name: personal.motherName, languages_known: personal.languagesKnown,
    is_disabled: personal.speciallyAbled === "yes", is_international_worker: personal.internationalWorker === "yes",
    ...form.address, permanent_same_as_current: form.address.permanent_same_as_current === "true",
    emergency_name: contact?.name ?? "", emergency_relationship: contact?.relationship ?? "",
    emergency_phone: contact?.phone ?? "", emergency_email: contact?.email ?? "",
    account_holder_name: statutory.account_holder_name, account_type: statutory.account_type, bank_name: statutory.bank_name,
    bank_branch_name: statutory.bank_branch_address, name_as_per_aadhar: statutory.name_as_per_aadhar,
    pf_covered: statutory.pf_covered === "true", esi_covered: statutory.esi_covered === "true", esi_number: statutory.esi_number,
    uan_number: statutory.uan_number, pan_number: statutory.pan_number, aadhaar_number: statutory.aadhaar_number,
    account_number: statutory.account_number, ifsc_code: statutory.ifsc_code,
    passport_number: statutory.passport_number, passport_expiry: statutory.passport_expiry || null,
    passport_issue_date: statutory.passport_issue_date || null, passport_place_of_issue: statutory.passport_place_of_issue,
    passport_country_of_issue: statutory.passport_country_of_issue,
    core_skills: form.coreSkills, certifications: form.certifications,
  };
}

export const isSame = (first: unknown, second: unknown): boolean => JSON.stringify(first) === JSON.stringify(second);

/** The address and the emergency contact are each one record: a change to one line sends all of its lines. */
const GROUPS = [/^(current|permanent)_/, /^emergency_/];

/** Only what differs from the loaded record. The name, joining date, Employee ID, employment type, Company Code and position are never
 * part of it. The contact details are added by editRecordContact.ts. */
export function changedEmployeeFields(before: EditRecordForm, now: EditRecordForm): Record<string, unknown> {
  const stored = employeeFields(before);
  const typed: Record<string, unknown> = { ...employeeFields(now), ...parentNames(now) };
  const changed = Object.keys(typed).filter(key => !isSame(stored[key], typed[key]));
  const groups = GROUPS.filter(group => changed.some(key => group.test(key)));
  const sent = Object.keys(typed).filter(key => changed.includes(key) || groups.some(group => group.test(key)));
  return Object.fromEntries(sent.map(key => [key, typed[key]]));
}
