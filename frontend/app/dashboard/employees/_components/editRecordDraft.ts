// A saved draft of "Edit full record" put back on top of the record as it is today.

import type { AddressFormFields } from "../../hire/[hireActionId]/_components/AddressFields";
import { EDIT_FORM_VERSION, type EditRecordForm } from "./editRecordForm";

/** What a stored draft may hold: today's form, or the first version's, which kept the address in camelCase under `values`. */
export type StoredDraft = Partial<EditRecordForm> & { values?: Record<string, string> };

const OLD_ADDRESS_NAMES: Record<keyof AddressFormFields, string> = {
  current_address: "currentAddress", current_address_line2: "currentAddressLine2", current_village: "currentVillage",
  current_district: "currentDistrict", current_state: "currentState", current_pin_code: "currentPinCode",
  permanent_address: "permanentAddress", permanent_address_line2: "permanentAddressLine2", permanent_village: "permanentVillage",
  permanent_district: "permanentDistrict", permanent_state: "permanentState", permanent_pin_code: "permanentPinCode",
  permanent_same_as_current: "permanentSameAsCurrent",
};

function oldAddress(loaded: AddressFormFields, values: Record<string, string>): AddressFormFields {
  const entries = Object.entries(OLD_ADDRESS_NAMES).map(([name, oldName]) => [name, values[oldName]] as const).filter(([, value]) => value !== undefined);
  return { ...loaded, ...Object.fromEntries(entries) };
}

/** The first version showed these fields without loading them, so what its draft holds is a default and not anybody's edit. */
function keepUnloaded(loaded: EditRecordForm, form: EditRecordForm): EditRecordForm {
  const { attendance_scheme, weekly_off_policy } = loaded.employment;
  const { speciallyAbled, internationalWorker } = loaded.personal;
  const { pf_covered, esi_covered, esi_number, passport_expiry, passport_issue_date, passport_place_of_issue, passport_country_of_issue } = loaded.statutory;
  const statutory = { pf_covered, esi_covered, esi_number, passport_expiry, passport_issue_date, passport_place_of_issue, passport_country_of_issue };
  return {
    ...form,
    personal: { ...form.personal, speciallyAbled, internationalWorker },
    employment: { ...form.employment, attendance_scheme, weekly_off_policy },
    statutory: { ...form.statutory, ...statutory },
  };
}

/** Until the third version the "personal email" of a draft was the Login ID: put back, it would change the wrong address. */
function keepEmails(loaded: EditRecordForm, form: EditRecordForm): EditRecordForm {
  const { loginEmail, personalEmail, workEmail } = loaded.personal;
  return { ...form, personal: { ...form.personal, loginEmail, personalEmail, workEmail } };
}

/** The form with the draft's edits. What cannot be edited here (name, joining date, employment type, Company Code) stays as on record. */
export function formFromDraft(loaded: EditRecordForm, draft: StoredDraft): EditRecordForm {
  const { values, version, ...parts } = draft;
  const known = Object.fromEntries(Object.entries(parts).filter(([key, value]) => key in loaded && value !== undefined && value !== null));
  const merged: EditRecordForm = { ...loaded, ...known, version: EDIT_FORM_VERSION };
  const { firstName, middleName, lastName } = loaded.personal;
  const { date_of_joining, employment_type, branch, work_location } = loaded.employment;
  const form: EditRecordForm = {
    ...merged,
    personal: { ...loaded.personal, ...merged.personal, firstName, middleName, lastName },
    employment: { ...loaded.employment, ...merged.employment, date_of_joining, employment_type, branch, work_location },
    statutory: { ...loaded.statutory, ...merged.statutory },
    address: values ? oldAddress(loaded.address, values) : merged.address,
    emergencyContacts: merged.emergencyContacts.length > 0 ? merged.emergencyContacts : loaded.emergencyContacts,
  };
  if (version === EDIT_FORM_VERSION) return form;
  const withEmails = keepEmails(loaded, form);
  return version === undefined || version < 2 ? keepUnloaded(loaded, withEmails) : withEmails;
}
