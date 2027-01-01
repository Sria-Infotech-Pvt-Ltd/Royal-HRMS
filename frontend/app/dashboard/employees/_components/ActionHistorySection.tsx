"use client";

// "Action History" in the employee panel: what is on record, changes that wait for their date (they can be called off here), and
// requests that have not taken effect yet.

import { useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import clientApi from "@/lib/clientApi";
import { formatDateSlash } from "@/lib/formatDate";
import type { PersonnelActionRequest } from "@/types/personnelAction";
import { SectionCard } from "./EmployeeDrawerParts";

export interface ActionHistoryRow {
  action_type: string;
  reason_display: string;
  position_title: string;
  org_unit_name: string;
  status_display: string;
  effective_from: string;
  effective_to: string;
  is_current: boolean;
  /** Only on a change that waits for its date. */
  scheduled_change_id?: string;
  can_cancel?: boolean;
}

interface Props {
  employeeCode: string;
  rows: ActionHistoryRow[] | null | undefined;
  openRequests: PersonnelActionRequest[];
  /** A waiting change was called off: read the history again. */
  onCancelled: () => void;
}

export default function ActionHistorySection({ employeeCode, rows, openRequests, onCancelled }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const [cancelling, setCancelling] = useState<ActionHistoryRow | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function cancelChange() {
    if (!cancelling?.scheduled_change_id) return;
    setIsSaving(true);
    try {
      await clientApi.post(API.employees.employmentChangeCancel(employeeCode, cancelling.scheduled_change_id));
      showToast(t("Scheduled change cancelled."), "success");
      onCancelled();
    } catch (err: unknown) {
      showToast(parseApiError(err, t("Something went wrong. Please try again.")).message, "error");
    } finally {
      setIsSaving(false);
      setCancelling(null);
    }
  }

  return (
    <SectionCard title={t("Action History")} list={false}>
      {!rows || rows.length === 0 ? <p className="hint">{t("No lifecycle events on record yet.")}</p> : rows.map((row, index) => (
        <div key={row.scheduled_change_id ?? index} className={`actrow${row.is_current ? " live" : row.scheduled_change_id ? " future" : ""}`}>
          <span className="bar" />
          <div className="meta">
            <div className="t1">
              {row.action_type}
              {row.is_current && <span className="chip ok">{t("Current")}</span>}
              {row.scheduled_change_id && <span className="chip warn">{t("Scheduled")}</span>}
            </div>
            <div className="t2">
              {[row.reason_display, row.position_title, row.org_unit_name, row.scheduled_change_id ? "" : row.status_display].filter(Boolean).join(" · ")}
            </div>
          </div>
          <div className="dates" style={{ textAlign: "right" }}>
            {formatDateSlash(row.effective_from)}
            <div className="actdel">{t("to {date}", { date: formatDateSlash(row.effective_to) })}</div>
            {row.can_cancel && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCancelling(row)}>{t("Cancel this change")}</button>}
          </div>
        </div>
      ))}
      {openRequests.map(request => <OpenRequestRow key={request.id} request={request} />)}
      {cancelling && (
        <ConfirmModal
          title={t("Cancel this change?")} danger saving={isSaving} confirmLabel={t("Cancel this change")}
          body={t("{action}, planned for {date}, will not take effect. The employee's record stays as it is.", { action: cancelling.action_type, date: formatDateSlash(cancelling.effective_from) })}
          onConfirm={cancelChange} onCancel={() => setCancelling(null)}
        />
      )}
    </SectionCard>
  );
}

function OpenRequestRow({ request }: { request: PersonnelActionRequest }) {
  const t = useT();
  return (
    <div className="actrow future">
      <span className="bar" />
      <div className="meta">
        <div className="t1">
          {request.action_label}
          <span className={`chip ${request.status === "pending" ? "warn" : "crit"}`}>{request.status_display}</span>
        </div>
        <div className="t2">
          {t("Raised by {name}", { name: request.raised_by_name })} · {t("Approver:")} {request.status === "pending" ? request.current_step_label : request.route}
          {request.status === "rejected" && request.decision_note ? ` · ${request.decision_note}` : ""}
          {request.status === "failed" && request.apply_error ? ` · ${request.apply_error}` : ""}
        </div>
      </div>
      <div className="dates" style={{ textAlign: "right" }}>
        <div className="actdel">{t("effective {date}", { date: formatDateSlash(request.effective_from) })}</div>
      </div>
    </div>
  );
}
