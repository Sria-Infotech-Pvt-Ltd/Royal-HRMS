import type { SeparationRequest } from "@/types/separation";
import { formatNoticeDate, formatNoticePeriod, noticeRemainingLabel } from "@/lib/noticePeriod";
import { fmtDate } from "../../_workflow";

function ReadField({ label, value }: { label: string; value: string }) {
  return (
    <div className="field-group">
      <label className="field-label">{label}</label>
      <input className="field-input" value={value || "—"} disabled />
    </div>
  );
}

export default function SeparationDetailsSection({ r }: { r: SeparationRequest }) {
  return (
    <div className="card mb-16">
      <div className="card-header">
        <span className="card-title"><i className="ti ti-file-description" /> Separation Details</span>
      </div>
      <div className="card-body">
        <div className="form-row cols-2">
          <ReadField label="Request Reference" value={r.request_ref} />
          <ReadField label="Created By" value={r.created_by_name} />
        </div>
        <div className="form-row cols-2">
          <ReadField label="Separation Type" value={r.separation_type_display} />
          <ReadField label="Reason" value={r.reason_display} />
        </div>
        <div className="form-row cols-2">
          <ReadField label="Request Date" value={fmtDate(r.request_date)} />
          <ReadField label="Proposed Last Working Day" value={fmtDate(r.proposed_last_working_day)} />
        </div>
        <div className="form-row cols-2">
          <ReadField label="Notice Period" value={`${r.notice_period_days} days`} />
          <ReadField label="Assigned Notice Period" value={formatNoticePeriod(r.assigned_notice_period_days)} />
        </div>
        <ReadField
          label="Expected Last Working Day (request date + notice)"
          value={formatNoticeDate(r.expected_last_working_day)}
        />
        {r.confirmed_last_working_day && (
          <>
            <div className="form-row cols-2">
              <ReadField label="Approved On" value={formatNoticeDate(r.approved_at)} />
              <ReadField label="Confirmed Last Working Day" value={formatNoticeDate(r.confirmed_last_working_day)} />
            </div>
            <ReadField label="Notice Countdown" value={noticeRemainingLabel(r.days_remaining, r.notice_status)} />
          </>
        )}
        {r.original_last_working_day && (
          <ReadField label="Originally Approved Last Working Day" value={fmtDate(r.original_last_working_day)} />
        )}
        {r.separated_at && (
          <ReadField label="Employee Separated On" value={formatNoticeDate(r.separated_at)} />
        )}
        {r.withdrawn_at && (
          <div className="form-row cols-2">
            <ReadField label="Withdrawn On" value={formatNoticeDate(r.withdrawn_at)} />
            <ReadField label="Withdrawal Reason" value={r.withdrawal_reason || ""} />
          </div>
        )}
        {!!r.date_changes?.length && (
          <div className="field-group">
            <label className="field-label">Last Working Day Changes</label>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Changed On</th><th>From</th><th>To</th><th>Reason</th><th>Changed By</th></tr>
                </thead>
                <tbody>
                  {r.date_changes.map(c => (
                    <tr key={c.changed_at}>
                      <td>{formatNoticeDate(c.changed_at)}</td>
                      <td>{fmtDate(c.old_date)}</td>
                      <td>{fmtDate(c.new_date)}</td>
                      <td>{c.reason}</td>
                      <td>{c.changed_by || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
        <div className="field-group">
          <label className="field-label">Comments</label>
          <textarea className="field-input" rows={2} value={r.comments || "—"} disabled style={{ resize: "vertical" }} />
        </div>
        {r.document_url && (
          <div className="field-group">
            <label className="field-label">Document</label>
            <a href={r.document_url} target="_blank" rel="noopener noreferrer" className="btn btn-outline btn-sm" style={{ width: "fit-content" }}>
              <i className="ti ti-file-download" /> View / Download Document
            </a>
          </div>
        )}
      </div>
    </div>
  );
}
