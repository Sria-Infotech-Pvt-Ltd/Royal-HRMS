"use client";

// "Time Management" in the employee panel: whether this employee is excluded from attendance, Face ID, leave balances and their
// reminders, and the switch for it. The server decides who may change it (`can_change`) and records every change with its reason.

import { useState } from "react";
import RefModal from "@/components/employees/RefModal";
import FieldError from "@/components/shared/FieldError";
import { useToast } from "@/components/ToastProvider";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import clientApi from "@/lib/clientApi";
import { formatDate } from "@/lib/formatDate";
import { Row, SectionCard } from "./EmployeeDrawerParts";

export interface TimeExclusionSetting {
  is_excluded: boolean;
  since: string | null;
  reason: string;
  changed_by: string;
  can_change: boolean;
  is_ready: boolean;
  waiting_message: string;
}

interface Props {
  employeeCode: string;
  /** The setting was changed: the audit trail and the leave balances have to be read again. */
  onChanged: () => void;
}

export default function TimeManagementSection({ employeeCode, onChanged }: Props) {
  const t = useT();
  const { data: setting, refetch } = useFetch<TimeExclusionSetting>(API.employees.timeExclusion(employeeCode));
  const [isOpen, setIsOpen] = useState(false);
  if (!setting) return null;   // still loading, or this viewer may not see it
  const { is_excluded: isExcluded } = setting;
  return (
    <SectionCard title={t("Time Management")}>
      <Row label={t("Attendance and leave")} valueNode={
        <>
          <span className={`chip ${isExcluded ? "warn" : "ok"}`}>{isExcluded ? t("Excluded") : t("Included")}</span>
          {setting.can_change && (
            <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: 8, padding: "2px 8px", textTransform: "none", letterSpacing: 0 }} onClick={() => setIsOpen(true)}>
              <i className={`ti ${isExcluded ? "ti-clock-play" : "ti-clock-off"}`} aria-hidden="true" /> {isExcluded ? t("Include again") : t("Exclude")}
            </button>
          )}
        </>
      } />
      {isExcluded && <Row label={t("Excluded since")} value={formatDate(setting.since)} />}
      {isExcluded && <Row label={t("Reason")} value={setting.reason} />}
      {isExcluded && setting.changed_by && <Row label={t("Set by")} value={setting.changed_by} />}
      {!setting.is_ready && <Row label={t("Setting")} value={setting.waiting_message} />}
      {isOpen && (
        <ExclusionDialog employeeCode={employeeCode} isExcluded={isExcluded} onClose={() => setIsOpen(false)}
          onSaved={() => { setIsOpen(false); refetch(); onChanged(); }} />
      )}
    </SectionCard>
  );
}

function ExclusionDialog({ employeeCode, isExcluded, onClose, onSaved }: { employeeCode: string; isExcluded: boolean; onClose: () => void; onSaved: () => void }) {
  const t = useT();
  const { showToast } = useToast();
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const action = isExcluded ? t("Include again") : t("Exclude");

  async function save() {
    if (!reason.trim()) { setProblem(t("Enter the reason for this change.")); return; }
    setProblem("");
    setIsSaving(true);
    try {
      await clientApi.put(API.employees.timeExclusion(employeeCode), { is_excluded: !isExcluded, reason });
      showToast(t("Time Management setting saved."), "success");
      onSaved();
    } catch (err: unknown) {
      const { message, fieldErrors } = parseApiError(err, t("Something went wrong. Please try again."));
      setProblem(fieldErrors.reason ?? message);
      setIsSaving(false);
    }
  }

  return (
    <RefModal
      title={action} accent={t("Time Management")} maxWidth={560} onClose={onClose} closeDisabled={isSaving}
      subtitle={isExcluded
        ? t("From today attendance, Face ID, leave balances and reminders apply to this employee again.")
        : t("From today there is no attendance, no Face ID or biometric punch, no leave balance, no work from home and no attendance reminder for this employee.")}
      actions={
        <>
          <button type="button" className="rvbtn ghost" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button type="button" className="rvbtn pri" onClick={save} disabled={isSaving}>{isSaving ? t("Saving…") : action}</button>
        </>
      }
    >
      <p style={{ margin: 0 }}>{t("Pay, documents, approvals and everything else stay as they are. Attendance and leave recorded before stay on the record.")}</p>
      <div className="f">
        <label htmlFor="exclusion-reason">{t("Reason")} <span className="req">*</span></label>
        <textarea id="exclusion-reason" className="finput" rows={3} maxLength={300} value={reason} onChange={event => setReason(event.target.value)} />
        <FieldError message={problem} />
      </div>
    </RefModal>
  );
}
