"use client";

import { SectionCard, Row } from "@/app/dashboard/employees/_components/EmployeeDrawerParts";
import { useT } from "@/hooks/useI18n";
import { formatFileSize } from "@/lib/documentFile";
import { formatDate, formatDateTime } from "@/lib/formatDate";
import type { PositionChangeDetail, PositionChangeDocument } from "@/types/positionChange";
import PositionChangeStatusChip from "./PositionChangeStatusChip";
import PositionMove from "./PositionMove";

interface Props {
  request: PositionChangeDetail;
  onOpenFile: (file: PositionChangeDocument) => void;
}

export default function PositionChangeDetailBody({ request, onOpenFile }: Props) {
  const t = useT();
  return (
    <>
      {request.apply_error && <div className="note warn" role="alert"><b>{t("This approved change could not take effect.")}</b>{request.apply_error}</div>}
      <PositionMove from={request.current_position} fromDepartment={request.current_department} to={request.new_position} toDepartment={request.new_department} />
      <SectionCard title={t("Request")}>
        <Row label={t("Status")} valueNode={<PositionChangeStatusChip status={request.status} isScheduled={request.is_scheduled} effectiveDate={request.effective_date} />} />
        <Row label={t("Employee name")} value={request.employee.name} />
        <Row label={t("Employee ID")} value={request.employee.employee_id} />
        <Row label={t("Reporting manager")} value={request.current_reporting_manager?.name} />
        <Row label={t("New reporting manager")} value={request.new_reporting_manager?.name ?? t("Follows the new position")} />
        <Row label={t("Change type")} value={request.change_type_display ? t(request.change_type_display) : null} />
        <Row label={t("Effective date")} value={formatDate(request.effective_date)} />
        <Row label={t("Requested by")} value={request.requested_by?.name} />
        <Row label={t("Request date")} value={formatDateTime(request.submitted_at)} />
      </SectionCard>
      <TextCard title={t("Reason for change")} text={request.reason} />
      {request.comments && <TextCard title={t("Additional comments")} text={request.comments} />}
      {request.is_admin_override && <TextCard title={t("Why an administrator raises this")} text={request.override_reason} />}
      <SectionCard title={t("Supporting documents")} list={false}>
        {request.documents.length === 0 ? <p className="hint">{t("No files attached.")}</p> : (
          <ul className="pcr-files">
            {request.documents.map(file => (
              <li key={file.id}>
                <i className="ti ti-file" aria-hidden /><span>{file.file_name}</span><small>{formatFileSize(file.file_size)}</small>
                <button type="button" className="rvbtn ghost" onClick={() => onOpenFile(file)} aria-label={t("Download {name}", { name: file.file_name })}><i className="ti ti-download" aria-hidden /></button>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
      {request.decided_at && <DecisionCard request={request} />}
    </>
  );
}

function TextCard({ title, text }: { title: string; text: string }) {
  return <SectionCard title={title} list={false}><p className="pcr-text">{text || "—"}</p></SectionCard>;
}

const DECIDED_BY_LABELS: Partial<Record<PositionChangeDetail["status"], string>> = { approved: "Approved by", rejected: "Rejected by", cancelled: "Cancelled by" };

function DecisionCard({ request }: { request: PositionChangeDetail }) {
  const t = useT();
  return (
    <SectionCard title={t("Decision")}>
      <Row label={t(DECIDED_BY_LABELS[request.status] ?? "Decided by")} value={request.decided_by?.name ?? t("System")} />
      <Row label={t("Decision date")} value={formatDateTime(request.decided_at)} />
      {request.applied_at && <Row label={t("Position updated")} value={formatDateTime(request.applied_at)} />}
      {request.decision_note && <p className="pcr-text">{request.decision_note}</p>}
    </SectionCard>
  );
}
