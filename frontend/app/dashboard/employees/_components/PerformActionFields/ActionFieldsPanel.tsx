"use client";

// The fields the chosen action may change, under "FIELDS THIS … MAY CHANGE" in the Perform an action modal.

import { useT } from "@/hooks/useI18n";
import type { PerformActionForm } from "@/hooks/usePerformActionForm";
import type { usePerformActionData } from "@/hooks/usePerformActionData";
import type { ProbationConfirmation } from "@/hooks/useProbationConfirmation";
import { PayChangeFields, ConfirmationFields, SeparationFields } from "./ActionFieldSections";
import { EmploymentTypeFields, OrgAssignmentFields } from "./EmploymentChangeFields";
import ProbationConfirmationFields from "./ProbationConfirmationFields";

interface ActionFieldsPanelProps {
  form: PerformActionForm;
  data: ReturnType<typeof usePerformActionData>;
  currentStatusLabel: string;
  confirmation: ProbationConfirmation;
  /** The action is sent for approval instead of being applied. */
  isRequest: boolean;
}

export default function ActionFieldsPanel({ form, data, currentStatusLabel, confirmation, isRequest }: ActionFieldsPanelProps) {
  const t = useT();
  const { values } = form;
  switch (values.actionType) {
    case "org_assignment":
      return (
        <OrgAssignmentFields form={form} isDirect={!isRequest} managerOptions={data.managerOptions} managerList={data.managerList}
          branchOptions={data.branchOptions} branchList={data.branchList} />
      );
    case "employment_type":
      return <EmploymentTypeFields form={form} currentType={data.detail?.employee_type ?? ""} />;
    case "pay_change":
      return <PayChangeFields annualCtc={values.annualCtc} setAnnualCtc={form.setAnnualCtc} />;
    case "confirmation":
      if (confirmation.isActive) {
        return <ProbationConfirmationFields confirmation={confirmation} annualCtc={values.annualCtc} setAnnualCtc={form.setAnnualCtc} effectiveFrom={values.effectiveFrom} />;
      }
      return <ConfirmationFields currentStatusLabel={currentStatusLabel} isExtended={values.reason === "extended_probation"} />;
    case "separation":
      return (
        <>
          <SeparationFields
            separationType={values.separationType} setSeparationType={form.setSeparationType} typeOptions={data.separationTypeOptions}
            lastWorkingDay={values.lastWorkingDay} setLastWorkingDay={form.setLastWorkingDay} resultingStatusLabel={t("Notice Period")}
          />
          <p className="hint">{t("Reason for this separation is captured in the full Separation module after this record is filed (real reason list already used there).")}</p>
        </>
      );
    default:
      return null;
  }
}
