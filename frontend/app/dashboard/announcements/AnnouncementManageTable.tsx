"use client";

// The management list for people who run announcements: every status, who it went to and how many have read it, with the row
// actions each person is allowed (Edit, Publish a draft, Archive a published one, Delete a draft or scheduled one).

import { useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import { CAT_LABEL } from "@/lib/announcementCategories";
import { PRIORITY_CHIP, PRIORITY_LABEL, STATUS_CHIP, STATUS_FILTERS, STATUS_LABEL } from "@/lib/announcementLifecycle";
import { formatDateTime } from "@/lib/formatDate";
import type { AnnouncementStatus, ManagePage, ManageRow } from "@/types/announcement";

interface Props {
  data:      ManagePage | null;
  loading:   boolean;
  error:     string | null;
  status:    "" | AnnouncementStatus;
  onStatus:  (status: "" | AnnouncementStatus) => void;
  onPage:    (page: number) => void;
  busyId:    number | null;
  onEdit:    (row: ManageRow) => void;
  onPublish: (row: ManageRow) => void;
  onArchive: (row: ManageRow) => void;
  onDelete:  (row: ManageRow) => void;
}

type Pending = { kind: "archive" | "delete"; row: ManageRow } | null;

function dateCell(row: ManageRow): string {
  if (row.status === "scheduled" && row.publish_at) return formatDateTime(row.publish_at);
  return row.published_at ? formatDateTime(row.published_at) : "—";
}

export default function AnnouncementManageTable(props: Props) {
  const t = useT();
  const { data, loading, error, status, busyId } = props;
  const [pending, setPending] = useState<Pending>(null);
  const rows = data?.results ?? [];

  function confirm() {
    if (!pending) return;
    if (pending.kind === "delete") props.onDelete(pending.row);
    else props.onArchive(pending.row);
    setPending(null);
  }

  return (
    <div className="panel" style={{ minHeight: 0 }}>
      <div className="toolbar" role="group" aria-label={t("Filter by status")}>
        {STATUS_FILTERS.map(option => {
          const count = data?.status_counts?.[option.value || "all"];
          return (
            <button key={option.value || "all"} type="button" aria-pressed={status === option.value}
              className={`btn btn-sm ${status === option.value ? "btn-filled" : "btn-ghost"}`} onClick={() => props.onStatus(option.value)}>
              {t(option.label)}{count !== undefined ? ` (${count})` : ""}
            </button>
          );
        })}
      </div>

      {error && <div className="alert alert-error" style={{ margin: "0 20px 12px" }}><i className="ti ti-alert-circle" /> {error}</div>}

      <div className="table-wrap" aria-busy={loading}>
        <table>
          <thead>
            <tr>
              <th>{t("Title")}</th><th>{t("Category")}</th><th>{t("Priority")}</th><th>{t("Audience")}</th>
              <th>{t("Published by")}</th><th>{t("Published date")}</th><th>{t("Status")}</th>
              <th style={{ textAlign: "right" }}>{t("Recipients")}</th><th style={{ textAlign: "right" }}>{t("Read")}</th>
              <th style={{ textAlign: "right" }}>{t("Unread")}</th><th><span className="sr-only">{t("Actions")}</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.id}>
                <td style={{ fontWeight: 600, maxWidth: 280 }}>
                  {row.is_pinned && <i className="ti ti-pin" title={t("Pinned")} aria-label={t("Pinned")} style={{ color: "var(--warn)", marginRight: 4 }} />}
                  {row.title}
                </td>
                <td>{t(CAT_LABEL[row.category] ?? row.category)}</td>
                <td><span className={`chip ${PRIORITY_CHIP[row.priority]}`}>{t(PRIORITY_LABEL[row.priority])}</span></td>
                <td>{row.visibility === "all" ? t("All Employees") : row.audience_label || "—"}</td>
                <td>{row.published_by_name || "—"}</td>
                <td style={{ whiteSpace: "nowrap" }}>{dateCell(row)}</td>
                <td><span className={`chip ${STATUS_CHIP[row.status]}`}>{t(STATUS_LABEL[row.status])}</span></td>
                <td style={{ textAlign: "right" }}>{row.recipients}</td>
                <td style={{ textAlign: "right" }}>{row.read}</td>
                <td style={{ textAlign: "right" }}>{row.unread}</td>
                <td style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                  <RowActions row={row} isBusy={busyId === row.id} disabled={busyId !== null}
                    onEdit={() => props.onEdit(row)} onPublish={() => props.onPublish(row)}
                    onArchive={() => setPending({ kind: "archive", row })} onDelete={() => setPending({ kind: "delete", row })} />
                </td>
              </tr>
            ))}
            {!loading && rows.length === 0 && (
              <tr><td colSpan={11} style={{ textAlign: "center", color: "var(--muted)", padding: 32 }}>{t("No announcements in this list.")}</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {data && (
        <Pagination page={data.page} totalPages={data.total_pages} totalCount={data.count} pageSize={data.page_size}
          itemLabel="announcements" onPageChange={props.onPage} />
      )}

      {pending && (
        <ConfirmModal
          title={pending.kind === "delete" ? t("Delete draft") : t("Archive announcement")}
          body={pending.kind === "delete"
            ? t("\"{title}\" will be deleted permanently with its attachments. Nobody has received it yet.", { title: pending.row.title })
            : t("\"{title}\" will be hidden from employees. It stays here under Archived with its read counts.", { title: pending.row.title })}
          confirmLabel={pending.kind === "delete" ? t("Delete") : t("Archive")}
          danger={pending.kind === "delete"}
          onConfirm={confirm}
          onCancel={() => setPending(null)}
        />
      )}
    </div>
  );
}

interface RowActionsProps {
  row: ManageRow; isBusy: boolean; disabled: boolean;
  onEdit: () => void; onPublish: () => void; onArchive: () => void; onDelete: () => void;
}

function RowActions({ row, isBusy, disabled, onEdit, onPublish, onArchive, onDelete }: RowActionsProps) {
  const t = useT();
  if (isBusy) return <i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} aria-label={t("Working…")} />;
  return (
    <span style={{ display: "inline-flex", gap: 4 }}>
      {row.can_edit && <button type="button" className="btn btn-ghost btn-sm" onClick={onEdit} disabled={disabled}><i className="ti ti-pencil" aria-hidden="true" /> {t("Edit")}</button>}
      {row.can_publish && row.status === "draft" && <button type="button" className="btn btn-ghost btn-sm" onClick={onPublish} disabled={disabled}><i className="ti ti-send" aria-hidden="true" /> {t("Publish")}</button>}
      {row.can_archive && <button type="button" className="btn btn-ghost btn-sm" onClick={onArchive} disabled={disabled}><i className="ti ti-archive" aria-hidden="true" /> {t("Archive")}</button>}
      {row.can_delete && <button type="button" className="btn btn-ghost btn-sm" style={{ color: "var(--crit)" }} onClick={onDelete} disabled={disabled}><i className="ti ti-trash" aria-hidden="true" /> {t("Delete")}</button>}
    </span>
  );
}
