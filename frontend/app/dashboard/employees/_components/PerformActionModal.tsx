"use client";

// Unified "Perform an action" modal for the Employee Directory — replaces
// both EmployeeRowActionsMenu's old inline "Deactivate" toggle and the
// Employee Detail page's ActionMenu dropdown (which deep-linked to the
// Promotion/Salary tabs and had its own small Confirmation modal). Every
// action funnels through this one flow instead: Org assignment (dotted-line
// manager, Company Code and work location), Employment type, Pay change,
// Confirmation and Separation. submitPerformAction() in lib/performAction.ts
// says which endpoint each one uses.
// The form values live in usePerformActionForm, the data in usePerformActionData,
// and the BEFORE → AFTER rows are built in lib/performActionRows.ts.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import RefModal from "@/components/employees/RefModal";
import DateInput from "@/components/shared/DateInput";
import { getStoredUser } from "@/lib/auth";
import { usePermission } from "@/hooks/usePermission";
import { useToast } from "@/components/ToastProvider";
import { usePerformActionForm } from "@/hooks/usePerformActionForm";
import { usePerformActionData } from "@/hooks/usePerformActionData";
import { useProbationConfirmation } from "@/hooks/useProbationConfirmation";
import { dayBefore, formatRecordDate, submitPerformAction, validatePerformAction } from "@/lib/performAction";
import { buildDiffRows, buildNotChangedRows } from "@/lib/performActionRows";
import { fullName, type Employee } from "../_data";
import {
  ACTION_LABELS, approvalRouteFor, reversibilityNote,
  CONFIRMATION_REASONS, EMPLOYMENT_TYPE_REASONS, ORG_ASSIGNMENT_REASONS, PAY_CHANGE_REASONS,
  type ActionType, type ReasonOption,
} from "./PerformActionFields/types";
import { ReasonSelect } from "./PerformActionFields/ActionFieldSections";
import ActionFieldsPanel from "./PerformActionFields/ActionFieldsPanel";
import ActionSummarySections, { EmployeeDetailsCard } from "./PerformActionFields/ActionSummarySections";
import ConfirmationReview from "./PerformActionFields/ConfirmationReview";

const REASONS_FOR: Partial<Record<ActionType, ReasonOption[]>> = {
  org_assignment: ORG_ASSIGNMENT_REASONS, employment_type: EMPLOYMENT_TYPE_REASONS, pay_change: PAY_CHANGE_REASONS, confirmation: CONFIRMATION_REASONS,
};

interface PerformActionModalProps {
  employee: Employee;
  onClose: () => void;
  /** Called after a successful apply so the caller can refetch/refresh. */
  onApplied: () => void;
  initialActionType?: ActionType;
}

export default function PerformActionModal({ employee, onClose, onApplied, initialActionType }: PerformActionModalProps) {
  const t = useT();
  const form = usePerformActionForm(initialActionType);
  const { values } = form;
  const { actionType, effectiveFrom, separationConfirmed } = values;
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  // Anyone holding employees.edit (HR / Branch Admin / System Admin) applies
  // these actions directly, exactly as before. A Reporting Manager only holds
  // employees.raise_action: their submission becomes a pending request that
  // the approvers on its route must approve (apps.accounts personnel-action
  // requests). Separation is excluded — it has its own approval workflow.
  const canEdit  = usePermission("employees.edit");
  const canRaise = usePermission("employees.raise_action");
  const canChangeType = usePermission("employees.confirm") && canEdit;
  const { showToast } = useToast();
  const raisesRequest = !canEdit && canRaise && actionType !== "separation";

  // "Probation completed" also gives a permanent ID, a salary and letters: it has more fields and a summary before the final step.
  const confirmation = useProbationConfirmation({
    employeeCode: employee.code, annualCtc: values.annualCtc, effectiveFrom,
    isActive: actionType === "confirmation" && values.reason === "probation_completed" && !raisesRequest,
  });
  const data = usePerformActionData(employee, actionType);
  const { detail, currentRecord } = data;
  const currentUser = getStoredUser();
  const currentStatusLabel = detail?.employment_status === "confirmed" ? "Confirmed" : "Probation";
  const currentManagerName = detail?.reporting_manager?.name ?? employee.reportingManagerName ?? null;
  const rowContext = { employee, detail, currentRecord, currentStatusLabel, currentManagerName };
  const diffRows = buildDiffRows(values, data, rowContext);
  const notChangedRows = buildNotChangedRows(values, rowContext);

  const route = actionType ? approvalRouteFor(actionType, currentManagerName, false, raisesRequest) : "";
  const reversibility = actionType ? reversibilityNote(actionType) : null;

  function chooseActionType(next: ActionType | "") {
    form.setActionType(next);
    setErr("");
  }

  async function submit() {
    const validation = validatePerformAction(values, currentStatusLabel, t) || (confirmation.isActive && !confirmation.isReady ? t("Enter the annual CTC and clear everything listed below first.") : "");
    if (validation) { setErr(validation); return; }
    if (confirmation.isActive && !confirmation.isReviewing) { setErr(""); confirmation.setReviewing(true); return; }
    setSaving(true);
    setErr("");
    try {
      if (confirmation.isActive) showToast(await confirmation.apply(), "success");
      else {
        const waiting = await submitPerformAction({ employeeCode: employee.code, employeeUuid: detail?.uuid ?? null, values, raisesRequest });
        if (waiting) showToast(waiting, "success");
      }
      if (raisesRequest) showToast(t("{action} sent for approval.", { action: t(ACTION_LABELS[actionType as ActionType]) }), "success");
      onApplied();
      onClose();
    } catch (error: unknown) {
      const msg = (error as { response?: { data?: { message?: string } } })?.response?.data?.message;
      setErr(msg ?? t("Failed to apply this action. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  const applyDisabled = saving || (actionType === "separation" && !separationConfirmed) || (confirmation.isActive && !confirmation.isReady);
  const applyLabel = confirmation.isReviewing ? (confirmation.isWaiting ? t("Schedule for {date}", { date: formatRecordDate(effectiveFrom) }) : t("Confirm employee")) : raisesRequest ? t("Raise for approval") : t("Apply action");

  const footParams = { end: dayBefore(effectiveFrom) === "—" ? "—" : formatRecordDate(dayBefore(effectiveFrom)), start: formatRecordDate(effectiveFrom) };
  const footNote = effectiveFrom
    ? (raisesRequest
      ? t("If approved, the current record will be delimited to {end}; the new record runs {start} → 31/12/9999.", footParams)
      : t("Current record will be delimited to {end}; the new record runs {start} → 31/12/9999.", footParams))
    : "";
  const subtitleParams = { name: fullName(employee), code: employee.code, from: currentRecord ? formatRecordDate(currentRecord.effective_from) : "", to: currentRecord ? formatRecordDate(currentRecord.effective_to) : "" };

  return (
    <RefModal
      title={t("Perform an")} accent={t("action")}
      subtitle={currentRecord ? t("{name} · {code} — current record runs {from} to {to}.", subtitleParams) : t("{name} · {code} — current record runs — to 31/12/9999.", subtitleParams)}
      onClose={onClose}
      closeDisabled={saving}
      note={footNote}
      actions={
        <>
          {confirmation.isReviewing
            ? <button onClick={() => confirmation.setReviewing(false)} disabled={saving} className="rvbtn ghost" type="button">{t("Back")}</button>
            : <button onClick={onClose} disabled={saving} className="rvbtn ghost" type="button">{t("Cancel")}</button>}
          <button onClick={submit} disabled={applyDisabled} className="rvbtn pri" type="button">
            {saving ? (raisesRequest ? t("Sending…") : t("Applying…")) : applyLabel}
          </button>
        </>
      }
    >
        {err && (
          <div className="alert alert-error" role="alert"><i className="ti ti-alert-circle" aria-hidden="true" /> {err}</div>
        )}

        {confirmation.isReviewing && confirmation.plan ? <ConfirmationReview confirmation={confirmation} plan={confirmation.plan} effectiveFrom={effectiveFrom} /> : (<>
        <div className="sechead">{t("ACTION")}</div>
        <div className="g3">
          <div className="f">
            <label>{t("Action type")} <span className="req">*</span></label>
            <select value={actionType} onChange={e => chooseActionType(e.target.value as ActionType)} className="finput" style={{ cursor: "pointer" }}>
              <option value="">{t("Select an action type")}</option>
              <option value="org_assignment">{t("Org assignment")}</option>
              {canChangeType && <option value="employment_type">{t("Employment type change")}</option>}
              <option value="pay_change">{t("Pay change")}</option>
              <option value="confirmation">{t("Confirmation")}</option>
              <option value="separation">{t("Separation")}</option>
            </select>
          </div>
          {actionType !== "separation" && (
            <ReasonSelect reason={values.reason} setReason={form.setReason} options={actionType ? REASONS_FOR[actionType] ?? [] : []} actionChosen={!!actionType} />
          )}
          <div className="f">
            <label>{t("Effective from")} <span className="req">*</span></label>
            <DateInput value={effectiveFrom} onChange={isoDate => form.setEffectiveFrom(isoDate)} className="finput" />
          </div>
        </div>

        <div className="divider" />
        <div className="sechead">{actionType ? t("FIELDS THIS {action} MAY CHANGE", { action: t(ACTION_LABELS[actionType]).toUpperCase() }) : t("FIELDS THIS ACTION MAY CHANGE")}</div>
        {!actionType && <div className="hint">{t("Choose an action above and the fields it may change will appear here.")}</div>}

        {actionType && (
          <>
            <ActionFieldsPanel isRequest={raisesRequest} form={form} data={data} currentStatusLabel={currentStatusLabel} confirmation={confirmation} />

            <ActionSummarySections
              employee={employee}
              actionType={actionType}
              diffRows={diffRows}
              rows={notChangedRows}
              route={t(route)}
              effectiveFromLabel={formatRecordDate(effectiveFrom)}
              raisedByName={currentUser?.name ?? "—"}
              raisedByRole={currentUser?.designation || "—"}
              // Never null here: an action type is chosen.
              reversibility={reversibility as { text: string; tone: "purple" | "amber" }}
              separationConfirmed={separationConfirmed}
              setSeparationConfirmed={form.setSeparationConfirmed}
              requiresApproval={raisesRequest}
              statusNote={confirmation.isActive ? t("You check a summary first. It is then applied at once. For a later effective date you can also choose to wait.") : undefined}
            />
          </>
        )}

        {!actionType && <EmployeeDetailsCard employee={employee} rows={notChangedRows} />}
        </>)}
    </RefModal>
  );
}
