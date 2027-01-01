"use client";

// Edit record > Family & nomination and Assets: the shared components of the hire wizard, holding this form's rows.

import AssetsList from "@/app/onboarding/_components/AssetsList";
import FamilyNominationStep from "@/app/onboarding/_components/FamilyNominationStep";
import { useT } from "@/hooks/useI18n";
import { nextTempId, type EditRecordForm } from "./editRecordForm";

interface Props {
  form: EditRecordForm;
  onChange: (change: (form: EditRecordForm) => EditRecordForm) => void;
  /** This person may not read these rows, so they are not offered for editing. */
  isHidden: boolean;
}

function HiddenNote() {
  const t = useT();
  return <div className="alert alert-info">{t("Your role cannot see or change this section. Everything else can be edited.")}</div>;
}

export function EditRecordFamilyStep({ form, onChange, isHidden }: Props) {
  if (isHidden) return <HiddenNote />;
  return (
    <FamilyNominationStep employeeGender={form.personal.gender}
      familyEntries={form.familyEntries} nomineeEntries={form.nomineeEntries} error={null}
      onAddFamily={() => onChange(held => ({ ...held, familyEntries: [...held.familyEntries, { id: nextTempId(), name: "", relationship: "", date_of_birth: "", gender: "", blood_group: "", is_dependent: false }] }))}
      onFamilyFieldChange={(id, field, value) => onChange(held => ({ ...held, familyEntries: held.familyEntries.map(entry => (entry.id === id ? { ...entry, [field]: value } : entry)) }))}
      onRemoveFamily={id => onChange(held => ({
        ...held, familyEntries: held.familyEntries.filter(entry => entry.id !== id), nomineeEntries: held.nomineeEntries.filter(entry => entry.family_member !== id),
      }))}
      onAddNominee={() => onChange(held => ({ ...held, nomineeEntries: [...held.nomineeEntries, { id: nextTempId(), family_member: "", scheme: "epf_eps", share_percentage: "" }] }))}
      onNomineeFieldChange={(id, field, value) => onChange(held => ({ ...held, nomineeEntries: held.nomineeEntries.map(entry => (entry.id === id ? { ...entry, [field]: value } : entry)) }))}
      onRemoveNominee={id => onChange(held => ({ ...held, nomineeEntries: held.nomineeEntries.filter(entry => entry.id !== id) }))}
    />
  );
}

export function EditRecordAssetsStep({ form, onChange, isHidden }: Props) {
  if (isHidden) return <HiddenNote />;
  return (
    <div className="wiz-wide-add">
      <AssetsList
        entries={form.assetEntries} error={null}
        onAdd={() => onChange(held => ({ ...held, assetEntries: [...held.assetEntries, { id: nextTempId(), asset_type: "", tag_number: "", condition: "new" }] }))}
        onFieldChange={(id, field, value) => onChange(held => ({ ...held, assetEntries: held.assetEntries.map(entry => (entry.id === id ? { ...entry, [field]: value } : entry)) }))}
        onRemove={id => onChange(held => ({ ...held, assetEntries: held.assetEntries.filter(entry => entry.id !== id) }))}
      />
    </div>
  );
}
