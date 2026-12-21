"use client";

import { useT } from "@/hooks/useI18n";

export type AnnouncementsView = "feed" | "manage"

interface AnnouncementsHeaderProps {
  onBack: () => void
  /** Shows the "Create Announcement" button (announcements.create or superuser). */
  canCreate?: boolean
  onCreate?: () => void
  /** Shows the Feed / Manage switch (announcements.create or announcements.edit). */
  canManage?: boolean
  view?: AnnouncementsView
  onView?: (view: AnnouncementsView) => void
}

/** Title, the Feed / Manage switch for people who run announcements, a way back, and the Create button top right. */
export default function AnnouncementsHeader({ onBack, canCreate = false, onCreate, canManage = false, view = "feed", onView }: AnnouncementsHeaderProps) {
  const t = useT();
  return (
    <div className="page-header">
      <div>
        <div className="page-title">{t("Announcements")}</div>
        <div className="page-sub">{t("Company-wide news, policy updates, and celebrations")}</div>
      </div>
      <div className="page-actions">
        {canManage && onView && (
          <div className="seg" role="group" aria-label={t("Announcements view")}>
            <button type="button" aria-pressed={view === "feed"} onClick={() => onView("feed")}>
              <i className="ti ti-news" aria-hidden="true" /> {t("Feed")}
            </button>
            <button type="button" aria-pressed={view === "manage"} onClick={() => onView("manage")}>
              <i className="ti ti-table" aria-hidden="true" /> {t("Manage")}
            </button>
          </div>
        )}
        <button type="button" className="btn btn-ghost" onClick={onBack}>
          <i className="ti ti-arrow-left" /> {t("Back")}
        </button>
        {canCreate && onCreate && (
          <button type="button" className="btn btn-filled" onClick={onCreate}>
            <i className="ti ti-plus" aria-hidden="true" /> {t("Create Announcement")}
          </button>
        )}
      </div>
    </div>
  )
}
