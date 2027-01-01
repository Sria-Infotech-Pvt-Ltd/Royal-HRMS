"use client";

// Edit record > Personal identity. The name and the Employee ID are fixed once somebody is hired, so they are shown, not edited; a wrong
// name is corrected with "Correct name", which asks for a reason.
// Only what the employee record can store is asked for here.

import AddressFields from "../../hire/[hireActionId]/_components/AddressFields";
import CountrySelect from "@/components/CountrySelect";
import DateInput from "@/components/shared/DateInput";
import LanguagesSelect from "@/components/LanguagesSelect";
import PhoneInput from "@/components/PhoneInput";
import SuggestIconButton from "@/components/shared/SuggestIconButton";
import { ageInYears } from "@/app/onboarding/_components/nominationRules";
import { useT } from "@/hooks/useI18n";
import { MARITAL_STATUS_OPTIONS } from "@/lib/maritalStatus";
import CorrectNameButton from "./CorrectNameButton";
import { EditField, YesNoField } from "./EditRecordFields";
import EditRecordContactFields from "./EditRecordContactFields";
import type { ContactDraft } from "./editRecordContact";
import { parentName, type EditRecordForm, type PersonalIdentityDraft } from "./editRecordForm";

const EMERGENCY_RELATIONSHIPS = ["Spouse", "Parent", "Sibling", "Child", "Friend", "Other"];
const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];

interface Props {
  form: EditRecordForm;
  onChange: (change: (form: EditRecordForm) => EditRecordForm) => void;
  employeeCode: string;
  savedContact: ContactDraft;
  canEditContact: boolean;
  isLoginChangeConfirmed: boolean;
  onLoginChangeConfirmed: (isConfirmed: boolean) => void;
  onNameCorrected: () => void;
  /** The server's messages, by its field name. */
  errors: Record<string, string>;
}

export default function EditRecordPersonalStep(props: Props) {
  const { form, onChange, employeeCode, errors } = props;
  const t = useT();
  const { personal, address } = form;
  const contact = form.emergencyContacts.find(entry => entry.is_primary) ?? form.emergencyContacts[0];
  const set = (patch: Partial<PersonalIdentityDraft>) => onChange(held => ({ ...held, personal: { ...held.personal, ...patch } }));
  const setContact = (patch: Partial<typeof contact>) => onChange(held => ({ ...held, emergencyContacts: [{ ...contact, ...patch }] }));
  const age = ageInYears(personal.dateOfBirth);
  const suggestedName = [personal.salutation, personal.firstName, personal.middleName, personal.lastName].filter(Boolean).join(" ");
  const suggestedPlace = address.current_village || address.current_district;

  return (
    <>
      <div className="sechead">
        {t("Identity")}{" "}
        <CorrectNameButton employeeCode={employeeCode} onCorrected={props.onNameCorrected}
          name={{ first_name: personal.firstName, middle_name: personal.middleName, last_name: personal.lastName }} />
      </div>
      <div className="g3">
        <EditField label={t("Salutation")} isOptional>
          <select className="finput" value={personal.salutation} onChange={event => set({ salutation: event.target.value })}>
            <option value="">{t("Select")}</option>
            {["Mr.", "Ms.", "Mrs.", "Dr."].map(title => <option key={title} value={title}>{t(title)}</option>)}
          </select>
        </EditField>
        <EditField label={t("First name")} isRequired><input className="finput auto" readOnly value={personal.firstName} /></EditField>
        <EditField label={t("Middle name")} isOptional><input className="finput auto" readOnly value={personal.middleName} placeholder="—" /></EditField>
        <EditField label={t("Last name")} isRequired><input className="finput auto" readOnly value={personal.lastName} /></EditField>
        <EditField label={t("Display name")} hint={t("Shown across the app and in approvals.")} error={errors.display_name}>
          <div className="ai-field">
            <input className="finput" value={personal.displayName} onChange={event => set({ displayName: event.target.value })} />
            <SuggestIconButton title={t("Build the display name from the name above")} onClick={() => set({ displayName: suggestedName })}
              state={personal.displayName === suggestedName ? "done" : "ready"} />
          </div>
        </EditField>
        <EditField label={t("Employee ID")} hint={t("Permanent: it cannot be changed after onboarding.")}><input className="finput auto" readOnly value={employeeCode} /></EditField>
      </div>

      <div className="divider" />
      <div className="sechead">{t("Basic details")}</div>
      <div className="g3">
        <EditField label={t("Date of birth")} isRequired hint={age !== null ? t("Age {age}", { age }) : undefined} error={errors.date_of_birth}>
          <DateInput className="finput" value={personal.dateOfBirth} onChange={iso => set({ dateOfBirth: iso })} separator="-" />
        </EditField>
        <EditField label={t("Gender")} isRequired error={errors.gender}>
          <select className="finput" value={personal.gender} onChange={event => set({ gender: event.target.value })}>
            <option value="">{t("Select")}</option>
            <option value="male">{t("Male")}</option><option value="female">{t("Female")}</option><option value="other">{t("Other")}</option>
          </select>
        </EditField>
        <EditField label={t("Blood group")} isOptional>
          <select className="finput" value={personal.bloodGroup} onChange={event => set({ bloodGroup: event.target.value })}>
            <option value="">{t("Select")}</option>
            {BLOOD_GROUPS.map(group => <option key={group} value={group}>{group}</option>)}
          </select>
        </EditField>
        <EditField label={t("Marital status")}>
          <select className="finput" value={personal.maritalStatus} onChange={event => set({ maritalStatus: event.target.value })}>
            {!personal.maritalStatus && <option value="">{t("Select")}</option>}
            {MARITAL_STATUS_OPTIONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
          </select>
        </EditField>
        <EditField label={t("Nationality")} isRequired error={errors.nationality}>
          <CountrySelect value={personal.nationality} onChange={nationality => set({ nationality })} mode="demonym" inputClassName="finput" />
        </EditField>
        <EditField label={t("Place of birth")} isOptional>
          <div className="ai-field">
            <input className="finput" value={personal.placeOfBirth} onChange={event => set({ placeOfBirth: event.target.value })} placeholder={t("City / town")} />
            <SuggestIconButton title={t("Use the city of the current address")} onClick={() => { if (suggestedPlace) set({ placeOfBirth: suggestedPlace }); }}
              state={!suggestedPlace ? "waiting" : personal.placeOfBirth === suggestedPlace ? "done" : "ready"} />
          </div>
        </EditField>
        <EditField label={t("Father's name")} tag={t("FROM FAMILY")}>
          <input className="finput auto" readOnly value={parentName(form, "father", personal.fatherName)} placeholder={t("Set in Family & nomination")} />
        </EditField>
        <EditField label={t("Mother's name")} tag={t("FROM FAMILY")}>
          <input className="finput auto" readOnly value={parentName(form, "mother", personal.motherName)} placeholder={t("Set in Family & nomination")} />
        </EditField>
        <EditField label={t("Languages known")} isOptional>
          <LanguagesSelect value={personal.languagesKnown} onChange={languagesKnown => set({ languagesKnown })} inputClassName="finput" />
        </EditField>
      </div>

      <div className="divider" />
      <div className="sechead">{t("Statutory declarations")}</div>
      <div className="g3">
        <YesNoField label={t("Specially abled")} tag="RPwD" hint={t("Record-keeping obligation under the RPwD Act 2016.")}
          value={personal.speciallyAbled} onChange={speciallyAbled => set({ speciallyAbled })} />
        <YesNoField label={t("International worker")} tag="GOI" hint={t("Mandatory declaration on EPF Form 11.")}
          value={personal.internationalWorker} onChange={internationalWorker => set({ internationalWorker })} />
      </div>

      <div className="divider" />
      <div className="sechead">{t("Contact")}</div>
      <div className="g3">
        <EditRecordContactFields
          canEdit={props.canEditContact} value={personal} saved={props.savedContact} errors={errors} onChange={set}
          isLoginChangeConfirmed={props.isLoginChangeConfirmed} onLoginChangeConfirmed={props.onLoginChangeConfirmed}
        />
      </div>

      <div className="divider" />
      <AddressFields form={address} onFieldChange={(key, value) => onChange(held => ({ ...held, address: { ...held.address, [key]: value } }))} />

      <div className="divider" />
      <div className="sechead">{t("EMERGENCY CONTACT")}</div>
      <div className="g3">
        <EditField label={t("Name")} error={errors.emergency_name}>
          <input className="finput" value={contact.name} onChange={event => setContact({ name: event.target.value })} placeholder={t("Full name")} />
        </EditField>
        <EditField label={t("Relationship")} error={errors.emergency_relationship}>
          <select className="finput" value={contact.relationship} onChange={event => setContact({ relationship: event.target.value })}>
            <option value="">{t("Select")}</option>
            {contact.relationship && !EMERGENCY_RELATIONSHIPS.includes(contact.relationship) && <option value={contact.relationship}>{contact.relationship}</option>}
            {EMERGENCY_RELATIONSHIPS.map(relationship => <option key={relationship} value={relationship}>{t(relationship)}</option>)}
          </select>
        </EditField>
        <EditField label={t("Phone")} error={errors.emergency_phone}>
          <PhoneInput value={contact.phone} onChange={phone => setContact({ phone })} placeholder="90000 00000" inputClassName="finput" />
        </EditField>
        <EditField label={t("Email")} isOptional error={errors.emergency_email}>
          <input type="email" className="finput" value={contact.email} onChange={event => setContact({ email: event.target.value })} />
        </EditField>
      </div>
    </>
  );
}
