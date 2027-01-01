"use client";

import type { ReactNode } from "react";
import CountrySelect from "@/components/CountrySelect";
import DocumentLockNote from "@/components/documents/DocumentLockNote";
import SecretNumberField from "@/components/documents/SecretNumberField";
import DateInput from "@/components/shared/DateInput";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { NUMBER_RULES } from "@/lib/statutoryNumbers";
import { markField, type StatutoryFieldsProps } from "./statutoryDraft";

interface Props extends StatutoryFieldsProps {
  /** The upload button of a document, on a screen that uploads from this step. */
  renderDocument: (documentType: string, label: string) => ReactNode;
}

export default function GovernmentIdsSection({ value, onPatch, errors, onFile, lockFor, revealFor, renderDocument }: Props) {
  const t = useT();
  const hasPassport = [value.passport_number, onFile.passport_number, value.passport_issue_date, value.passport_expiry].some(Boolean);
  const isClosed = (field: string) => !hasPassport || lockFor(field) !== undefined;
  const isExpiryBeforeIssue = value.passport_issue_date !== "" && value.passport_expiry !== "" && value.passport_expiry <= value.passport_issue_date;
  return (
    <>
      <div className="sechead">{t("GOVERNMENT IDS")}</div>
      <div className="g3">
        <div {...markField("pan_number", errors)}>
          <SecretNumberField label={t("PAN")} isRequired value={value.pan_number} onChange={pan_number => onPatch({ pan_number })} rule={NUMBER_RULES.pan_number}
            onFile={onFile.pan_number} error={errors.pan_number} lock={lockFor("pan_number")} onReveal={revealFor("pan_number")}>
            {renderDocument("pan_card", "PAN card")}
          </SecretNumberField>
        </div>
        <div {...markField("aadhaar_number", errors)}>
          <SecretNumberField label={t("Aadhaar")} isRequired value={value.aadhaar_number} onChange={aadhaar_number => onPatch({ aadhaar_number })}
            rule={NUMBER_RULES.aadhaar_number} onFile={onFile.aadhaar_number} error={errors.aadhaar_number} lock={lockFor("aadhaar_number")}
            onReveal={revealFor("aadhaar_number")}>
            {renderDocument("aadhaar_card", "Aadhaar card")}
          </SecretNumberField>
        </div>
        <div className="f">
          <label>{t("Name as per Aadhaar")}</label>
          <input value={value.name_as_per_aadhar} onChange={event => onPatch({ name_as_per_aadhar: event.target.value })} disabled={lockFor("name_as_per_aadhar") !== undefined}
            placeholder={t("As printed on the Aadhaar card")} className="finput" />
          <DocumentLockNote lock={lockFor("name_as_per_aadhar")} />
        </div>
        <div {...markField("passport_number", errors)}>
          <SecretNumberField label={t("Passport")} value={value.passport_number} onChange={passport_number => onPatch({ passport_number })}
            rule={{ ...NUMBER_RULES.passport_number, placeholder: t("Optional") }} onFile={onFile.passport_number} error={errors.passport_number}
            lock={lockFor("passport_number")} onReveal={revealFor("passport_number")}>
            {renderDocument("passport_photo", "passport")}
          </SecretNumberField>
        </div>
        <div className="f">
          <label>{t("Passport issue date")}</label>
          <DateInput value={value.passport_issue_date} onChange={passport_issue_date => onPatch({ passport_issue_date })} disabled={isClosed("passport_issue_date")} className="finput" />
          <DocumentLockNote lock={lockFor("passport_issue_date")} />
        </div>
        <div {...markField("passport_expiry", errors)}>
          <label>{t("Passport expiry")}</label>
          <DateInput value={value.passport_expiry} onChange={passport_expiry => onPatch({ passport_expiry })} disabled={isClosed("passport_expiry")} className="finput" />
          {isExpiryBeforeIssue && !errors.passport_expiry && <div className="hint" style={{ color: "var(--error)" }}>{t("Expiry must be after the issue date.")}</div>}
          <FieldError message={errors.passport_expiry} />
          <DocumentLockNote lock={lockFor("passport_expiry")} />
        </div>
        <div className="f">
          <label>{t("Place of issue")}</label>
          <input value={value.passport_place_of_issue} onChange={event => onPatch({ passport_place_of_issue: event.target.value })} placeholder={t("e.g. Hyderabad")}
            disabled={isClosed("passport_place_of_issue")} className="finput" />
          <DocumentLockNote lock={lockFor("passport_place_of_issue")} />
        </div>
        <div className="f">
          <label>{t("Country of issue")}</label>
          <CountrySelect value={value.passport_country_of_issue} onChange={passport_country_of_issue => onPatch({ passport_country_of_issue })}
            mode="name" placeholder={t("Select country")} disabled={lockFor("passport_country_of_issue") !== undefined} />
          <DocumentLockNote lock={lockFor("passport_country_of_issue")} />
        </div>
      </div>
    </>
  );
}
