"use client";

import { useT } from "@/hooks/useI18n";
import { useApproverChoices } from "@/hooks/useApproverChoices";
import type { ApproverSelection, AutomaticApprovers, PersonRef } from "@/types/approvers";
import ApproverSelect from "./ApproverSelect";
import AutomaticPerson from "./AutomaticPerson";
import { stageLabels } from "./approverLabels";

interface Props {
  value: ApproverSelection;
  onChange: (next: ApproverSelection) => void;
  /** Set for an existing employee (so they are left out of their own lists); unset in the hire wizard. */
  employeeId?: string;
  errors?: Record<string, string>;
  /** The people chosen today, by the choice they are stored in. */
  assigned?: Partial<Record<keyof ApproverSelection, PersonRef | null>>;
  /** The reporting manager, L1 and L2 as the server finds them. */
  automatic?: AutomaticApprovers | null;
  disabled?: boolean;
}

/** Who somebody reports to and who approves their requests: shared by the hire wizard and the employee profile. The reporting manager,
 * L1 and L2 are shown as the organisation chart gives them; the dotted-line manager and the HR partner are searched and picked. */
export default function ApprovalAssignmentFields({ value, onChange, employeeId, errors = {}, assigned = {}, automatic, disabled }: Props) {
  const t = useT();
  const choices = useApproverChoices(employeeId);
  const labels = stageLabels(choices.rule);
  const isDottedLineChanged = value.dotted_line_manager_id !== (assigned.dotted_line_manager_id?.id ?? "");
  return (
    <>
      {choices.failed && <div className="alert alert-warn mb-16">{t("Could not load the list of people. Try again in a moment.")}</div>}
      <div className="fgrid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 14 }}>
        <AutomaticPerson label={t("Reporting manager")} source={t("FROM ORG CHART")} answer={automatic?.reporting_manager}
          hint={t("Decides promotions and appraisals. Changes by itself with the organisation chart.")} />
        <ApproverSelect
          label={t("Dotted-line manager")} value={value.dotted_line_manager_id} onChange={next => onChange({ ...value, dotted_line_manager_id: next })}
          options={choices.dottedLine} list={choices.lists.dottedLine} disabled={disabled} placeholder={t("None: the reporting manager does it")}
          hint={t("Runs the daily work and approves attendance, leave and other daily requests first.")} error={errors.dotted_line_manager_id}
          assigned={assigned.dotted_line_manager_id}
        />
        <AutomaticPerson label={labels.l1} source={t("AUTO")} answer={automatic?.l1}
          hint={employeeId && isDottedLineChanged ? t("Follows the new dotted-line manager after saving.") : undefined} />
        <AutomaticPerson label={labels.l2} source={t("AUTO")} answer={automatic?.l2} />
        <ApproverSelect
          label={t("HR partner")} value={value.hr_id} onChange={next => onChange({ ...value, hr_id: next })}
          options={choices.hrPartners} list={choices.lists.hrPartners} disabled={disabled} placeholder={t("The HR of the employee's branch")}
          hint={t("Used by every request that goes to HR.")} error={errors.hr_id} assigned={assigned.hr_id}
        />
      </div>
    </>
  );
}
