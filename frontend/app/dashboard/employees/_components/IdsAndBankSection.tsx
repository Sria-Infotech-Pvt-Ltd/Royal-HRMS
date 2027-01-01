"use client";

import { useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import type { IdsAndBankRecord, IdsBankField, RevealedNumbers } from "@/types/idsAndBank";
import { Row, SectionCard, titleCase } from "./EmployeeDrawerParts";
import IdsAndBankForm from "./IdsAndBankForm";
import PendingBankReview from "./PendingBankReview";
import { FIELD_LABELS, hiddenValue } from "@/lib/idsBankFields";

interface Props {
  employeeCode: string;
  /** The employee's own id in the system; empty until the record is loaded. */
  employeeUuid: string;
  record?: IdsAndBankRecord;
  /** The signed-in person looks at their own profile. */
  isSelf: boolean;
  revealed: RevealedNumbers | null;
  revealError: string | null;
  onSaved: () => void;
}

const NUMBER_ROWS = ["pan_number", "aadhaar_number", "passport_number"] as const;

/** Government IDs and the salary bank account, with the numbers hidden. Employees edit their own without a permission or an approval;
 * somebody else's are for HR. */
export default function IdsAndBankSection({ employeeCode, employeeUuid, record, isSelf, revealed, revealError, onSaved }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const signedIn = useCurrentUser();
  const mayView = usePermission("employees.view_sensitive");
  const mayEdit = usePermission("employees.edit");
  const isOwn = isSelf || (employeeUuid !== "" && signedIn?.userId === employeeUuid);
  const [isEditing, setIsEditing] = useState(false);
  const title = t("Government IDs & Bank · Masked");
  const isBankWaiting = record?.bank_change_status === "pending";
  const review = !isOwn && mayEdit && isBankWaiting && (
    <PendingBankReview employeeCode={employeeCode} pending={record.pending_bank ?? null} revealed={revealed} onDecided={onSaved} />
  );

  if (!isOwn && !mayView) {
    return (
      <SectionCard title={title}>
        {["PAN", "Aadhaar", "Bank account"].map(label => <Row key={label} label={t(label)} value={t("Permission required")} />)}
        {review}
      </SectionCard>
    );
  }

  const saved = () => {
    setIsEditing(false);
    showToast(t("Employee details updated successfully."), "success");
    onSaved();
  };
  const number = (field: IdsBankField) => revealed?.[field] || (record ? hiddenValue(record, field) : "");
  const canEdit = record !== undefined && employeeCode !== "" && (isOwn || mayEdit);

  return (
    <SectionCard title={title} list={!isEditing}>
      {revealError && <div className="alert alert-error mb-8" style={{ fontSize: 12 }}>{revealError}</div>}
      {isEditing && record ? (
        <IdsAndBankForm employeeCode={employeeCode} record={record} isOwn={isOwn} onSaved={saved} onCancel={() => setIsEditing(false)} />
      ) : (
        <>
          {NUMBER_ROWS.map(field => <Row key={field} mono label={t(FIELD_LABELS[field])} value={number(field)} />)}
          <Row label={t("Name as per Aadhaar")} value={revealed?.name_as_per_aadhar || record?.name_as_per_aadhar} />
          <Row mono label={t("UAN")} value={number("uan_number")} />
          <Row mono label={t("ESI number")} value={record?.esi_number} />
          <Row mono label={t("Bank account")} value={number("account_number")} />
          <Row mono label={t("IFSC")} value={number("ifsc_code")} />
          <Row label={t("Bank name")} value={record?.bank_name} />
          <Row label={t("Bank branch")} value={record?.bank_branch_name} />
          <Row label={t("Account holder name")} value={record?.account_holder_name} />
          <Row label={t("Account type")} value={titleCase(record?.account_type)} />
          {isOwn && isBankWaiting && (
            <p role="status" style={{ margin: "8px 0 0", fontSize: 12, color: "var(--warn)" }}>
              <i className="ti ti-clock" aria-hidden="true" /> {t("Waiting for HR approval: {fields}", { fields: t("Bank details") })}
            </p>
          )}
          {canEdit && (
            <button type="button" className="btn btn-ghost" style={{ marginTop: 8 }} onClick={() => setIsEditing(true)}>
              <i className="ti ti-edit" aria-hidden="true" /> {t("Edit")}
            </button>
          )}
        </>
      )}
      {review}
    </SectionCard>
  );
}
