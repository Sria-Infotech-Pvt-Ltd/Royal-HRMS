import { describe, expect, it } from "vitest";
import { formFromDraft } from "./editRecordDraft";
import { changedEmployeeFields, formFromEmployee, nextTempId, parentName, withFixedDetails, type EditRecordForm, type EditableEmployee } from "./editRecordForm";

const RECORD = {
  uuid: "u-1", employee_id: "9000001", full_name: "Asha Kiran Rao", first_name: "Asha", middle_name: "Kiran", last_name: "Rao", email: "asha@example.com", work_email: "asha@company.test", phone: "+91 9000000001",
  employee_type: "Permanent", branch: "Hyderabad", date_of_joining: "2026-01-05", work_mode: "office", probation_period_months: 1, notice_period_days: 60,
  attendance_scheme: "biometric", weekly_off_policy: "w-1", core_skills: "Django", certifications: "AWS",
  reporting_manager: { uuid: "m-1", name: "Vikram Rao" },
  profile: { personal_email: "asha.home@example.com", gender: "female", nationality: "Indian", date_of_birth: "1998-02-03", father_name: "Ramesh Rao", current_address: "Plot 1", current_state: "Telangana", pf_covered: true, esi_covered: true, esi_number: "", passport_expiry: "2030-01-01" },
} as unknown as EditableEmployee;   // only the parts the form reads

const loaded = () => formFromEmployee(RECORD);
const change = (edit: (form: EditRecordForm) => EditRecordForm) => changedEmployeeFields(loaded(), edit(loaded()));

describe("what a save sends", () => {
  it("is nothing when nothing was changed", () => expect(change(form => form)).toEqual({}));

  it("is only the field that was changed", () => {
    expect(change(form => ({ ...form, personal: { ...form.personal, displayName: "Asha R" } }))).toEqual({ display_name: "Asha R" });
    expect(change(form => ({ ...form, employment: { ...form.employment, notice_period_days: "90" } }))).toEqual({ notice_period_days: "90" });
  });

  it("never turns ESI or PF cover on or off by itself", () => {
    const sent = change(form => ({ ...form, personal: { ...form.personal, bloodGroup: "O+" } }));
    expect(sent).not.toHaveProperty("esi_covered");
    expect(sent).not.toHaveProperty("pf_covered");
    expect(loaded().statutory).toMatchObject({ esi_covered: "true", pf_covered: "true" });
  });

  it("never holds the name, the joining date, the Employee ID or the position, even if they differ", () => {
    const sent = change(form => ({ ...form, personal: { ...form.personal, firstName: "Other", lastName: "Person" }, employment: { ...form.employment, date_of_joining: "2025-01-01" } }));
    expect(sent).toEqual({});
  });

  it("sends an address, or an emergency contact, as one record", () => {
    const sent = change(form => ({ ...form, address: { ...form.address, current_address: "Plot 2" } }));
    expect(sent).toMatchObject({ current_address: "Plot 2", current_state: "Telangana", permanent_same_as_current: false });
    expect(sent).not.toHaveProperty("emergency_name");
  });

  it("takes the father's name from the family list, and keeps the one on record without him in it", () => {
    const withFather = (name: string) => change(form => ({ ...form, familyEntries: [{ id: "f", name, relationship: "father", date_of_birth: "", gender: "male", blood_group: "", is_dependent: false }] }));
    expect(withFather("Suresh Rao")).toEqual({ father_name: "Suresh Rao" });
    expect(withFather("Ramesh Rao")).toEqual({});
    expect(parentName(loaded(), "father", "Ramesh Rao")).toBe("Ramesh Rao");
  });

  it("clears a number and a person with nothing instead of an empty text", () => {
    expect(change(form => ({ ...form, employment: { ...form.employment, probation_period_months: "", dotted_line_manager_id: "m-2" } }))).toEqual({ probation_period_months: null, dotted_line_manager_id: "m-2" });
  });
});

describe("the details that change only in their own forms", () => {
  it("are never sent: employment type, Company Code and work location", () => {
    expect(change(form => ({ ...form, employment: { ...form.employment, employment_type: "Contract", branch: "Pune", work_location: "Elsewhere" } }))).toEqual({});
  });

  it("keep three separate addresses", () => {
    expect(loaded().personal).toMatchObject({ loginEmail: "asha@example.com", personalEmail: "asha.home@example.com", workEmail: "asha@company.test" });
  });

  it("follow the record after a name correction, and everything typed stays", () => {
    const corrected = { ...RECORD, last_name: "Sharma", full_name: "Asha Kiran Sharma" };
    const form = { ...loaded(), personal: { ...loaded().personal, bloodGroup: "O+" } };
    expect(withFixedDetails(form, corrected, RECORD).personal).toMatchObject({ lastName: "Sharma", displayName: "Asha Kiran Sharma", bloodGroup: "O+" });
    const named = { ...form, personal: { ...form.personal, displayName: "Ash" } };
    expect(withFixedDetails(named, corrected, RECORD).personal).toMatchObject({ lastName: "Sharma", displayName: "Ash" });
  });
});

describe("a saved draft", () => {
  it("brings back what was typed, but not a name or joining date from before", () => {
    const typed = loaded();
    const draft = { ...typed, personal: { ...typed.personal, displayName: "Asha R", firstName: "Old" }, employment: { ...typed.employment, date_of_joining: "2020-01-01", notice_period_days: "90" } };
    const form = formFromDraft(loaded(), draft);
    expect(form.personal).toMatchObject({ displayName: "Asha R", firstName: "Asha" });
    expect(form.employment).toMatchObject({ date_of_joining: "2026-01-05", notice_period_days: "90" });
  });

  it("of the first version puts no blanks over what that version never loaded", () => {
    const { version: _version, address: _address, ...old } = loaded();
    const draft = { ...old, statutory: { ...old.statutory, esi_covered: "false", passport_expiry: "" }, values: { currentAddress: "Plot 9" } };
    const form = formFromDraft(loaded(), draft);
    expect(form.statutory).toMatchObject({ esi_covered: "true", passport_expiry: "2030-01-01" });
    expect(form.address).toMatchObject({ current_address: "Plot 9", current_state: "Telangana" });
    expect(changedEmployeeFields(loaded(), form)).not.toHaveProperty("esi_covered");
  });

  it("from before the addresses were separated never changes the Login ID or another address", () => {
    const { loginEmail: _login, workEmail: _work, ...old } = loaded().personal;
    const draft = { ...loaded(), version: 2, personal: { ...old, displayName: "Asha R", personalEmail: "typed.login@example.com" } as EditRecordForm["personal"] };
    expect(formFromDraft(loaded(), draft).personal).toMatchObject({ displayName: "Asha R", loginEmail: "asha@example.com", personalEmail: "asha.home@example.com", workEmail: "asha@company.test" });
  });

  it("cannot give two rows the same temporary id", () => expect(nextTempId()).not.toBe(nextTempId()));
});
