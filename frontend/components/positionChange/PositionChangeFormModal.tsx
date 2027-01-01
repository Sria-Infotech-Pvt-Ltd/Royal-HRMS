"use client";

// "Change position": the request a reporting manager sends to HR. Saving a draft or submitting never changes the position; that
// happens only when HR approves the request. For a superuser, or somebody an administrator allowed to (is_direct), submitting IS the change: no approval, no draft.

import RefModal from "@/components/employees/RefModal";
import LoadingState from "@/components/LoadingState";
import { useConfirm } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { usePositionChangeForm, type FormAction } from "@/hooks/usePositionChangeForm";
import { formatDate } from "@/lib/formatDate";
import type { PositionChangeFormData, PositionPick } from "@/types/positionChange";
import PositionChangeDocuments from "./PositionChangeDocuments";
import PositionChangeFields from "./PositionChangeFields";
import "./positionChange.css";

interface Props {
  employeeCode: string;
  /** Chosen before the form was opened: it is filled in, over a saved draft too. */
  pick?: PositionPick;
  onClose: () => void;
  /** Called after a draft was saved or the request was submitted. */
  onSaved: () => void;
}

export default function PositionChangeFormModal({ employeeCode, pick, onClose, onSaved }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const confirm = useConfirm();
  const request = usePositionChangeForm(employeeCode, pick);
  const { form, busy } = request;
  const data = form.data;
  const isBlocked = !data?.can_raise || data.open_request !== null;
  const isDirect = data?.is_direct === true;

  function finish(message: string) {
    showToast(message, "success");
    onSaved();
    onClose();
  }

  async function save(action: FormAction) {
    if (action === "draft") {
      if (await request.saveDraft(t("Could not save. Please try again."))) finish(t("Draft saved."));
      return;
    }
    const stored = await request.submit(t("This step could not be completed. Please try again."));
    if (!stored) return;
    if (stored.status !== "approved") finish(t("Request submitted. HR has been notified."));
    else finish(stored.is_scheduled ? t("The position change is scheduled.") : t("The position was changed."));
  }

  async function close() {
    if (request.isDirty && !(await confirm({ title: t("Close without saving?"), body: t("What you have typed here is not saved."), confirmLabel: t("Close without saving") }))) return;
    onClose();
  }

  return (
    <RefModal
      title={t("Change")} accent={t("position")}
      subtitle={isDirect ? t("The position changes on the effective date, without an approval.") : t("The position stays as it is until HR approves this request.")}
      onClose={close} closeDisabled={busy !== null}
      note={data?.draft ? t("You are editing your saved draft.") : ""}
      actions={
        <div className="pcr-acts">
          <button type="button" className="rvbtn ghost" onClick={close} disabled={busy !== null}>{t("Cancel")}</button>
          {!isDirect && <button type="button" className="rvbtn" onClick={() => save("draft")} disabled={busy !== null || isBlocked}>{busy === "draft" ? t("Saving…") : t("Save as Draft")}</button>}
          <button type="button" className="rvbtn pri" onClick={() => save("submit")} disabled={busy !== null || isBlocked}>
            {busy === "submit" ? (isDirect ? t("Saving…") : t("Submitting…")) : (isDirect ? t("Change position") : t("Submit Request"))}
          </button>
        </div>
      }
    >
      {form.loading && !data && <LoadingState />}
      {form.error && <div className="note warn" role="alert">{t(form.error)}</div>}
      {data?.open_request && <OpenRequestNote openRequest={data.open_request} />}
      {request.formError && <div className="alert alert-error" role="alert">{t(request.formError)}</div>}
      {data && (
        <>
          <EmployeeFacts data={data} />
          <div className="divider" />
          <PositionChangeFields form={request} data={data} />
          <PositionChangeDocuments form={request} />
        </>
      )}
    </RefModal>
  );
}

/** Says which request has to be decided (or take effect) before another one can be raised. */
export function OpenRequestNote({ openRequest }: { openRequest: NonNullable<PositionChangeFormData["open_request"]> }) {
  const t = useT();
  return (
    <div className="note warn">
      {openRequest.is_scheduled
        ? t("{number} is approved and takes effect on {date}. Another change can be requested after that.", { number: openRequest.request_number, date: formatDate(openRequest.effective_date) })
        : t("{number} is waiting for HR approval. Another change can be requested after it is decided.", { number: openRequest.request_number })}
    </div>
  );
}

function EmployeeFacts({ data }: { data: PositionChangeFormData }) {
  const t = useT();
  const facts: [string, string | undefined][] = [
    [t("Employee name"), data.employee.name], [t("Employee ID"), data.employee.employee_id], [t("Department"), data.department],
    [t("Current position"), data.current_position], [t("Reporting manager"), data.reporting_manager?.name],
  ];
  return (
    <>
      <div className="sechead">{t("EMPLOYEE")}</div>
      <div className="g3">
        {facts.map(([label, value]) => (
          <div className="f" key={label}><label>{label}</label><input className="finput auto" readOnly tabIndex={-1} value={value || "—"} aria-label={label} /></div>
        ))}
      </div>
    </>
  );
}
