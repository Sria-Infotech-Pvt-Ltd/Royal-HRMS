"use client";

// One announcement in full on the Announcements page. Opening it counts a view and marks it read (useAnnouncementOpened); people
// who may change it get Edit and, once it is published, Archive.

import RefModal from "@/components/employees/RefModal";
import { useT } from "@/hooks/useI18n";
import { useAnnouncementOpened } from "@/hooks/useAnnouncementOpened";
import AnnouncementMarkers from "./AnnouncementMarkers";
import AnnouncementMedia from "./AnnouncementMedia";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { avatarColor, fullDateTime, CAT_BADGE, CAT_LABEL, type Announcement } from "./_data";

interface Props {
  announcement:  Announcement;
  isOwn:         boolean;
  onClose:       () => void;
  onEdit:        (announcement: Announcement) => void;
  onArchive:     (announcement: Announcement) => void;
  onToggleReact: (announcement: Announcement) => void;
  onRead:        (id: number) => void;
}

export default function AnnouncementDetailModal({ announcement, isOwn, onClose, onEdit, onArchive, onToggleReact, onRead }: Props) {
  const t = useT();
  useAnnouncementOpened(announcement, isOwn, onRead);
  const avatar = avatarColor(announcement.posted_by_name);
  const postedAt = announcement.published_at ?? announcement.created_at;
  const canArchive = announcement.can_edit && (announcement.status === "published" || announcement.status === "expired");
  const audience = announcement.visibility === "all"
    ? t("All Employees")
    : announcement.visibility === "department" ? announcement.target_org_unit_name : announcement.target_branch_name;

  const actions = (
    <>
      {canArchive && <button type="button" className="rvbtn" onClick={() => onArchive(announcement)}><i className="ti ti-archive" aria-hidden="true" /> {t("Archive")}</button>}
      {announcement.can_edit && <button type="button" className="rvbtn" onClick={() => onEdit(announcement)}><i className="ti ti-pencil" aria-hidden="true" /> {t("Edit")}</button>}
      <button type="button" className="rvbtn pri" onClick={onClose}>{t("Close")}</button>
    </>
  );

  return (
    <RefModal title={t("Announcement")} accent={t("details")} onClose={onClose} actions={actions}>
      <div className="ann-view-author-row">
        <HolderAvatar name={announcement.posted_by_name} photoUrl={announcement.posted_by_photo_url} style={{
          width: 40, height: 40, borderRadius: "50%", flexShrink: 0, background: avatar.bg, color: avatar.color,
          display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 700, fontSize: 14,
        }} />
        <div>
          <div className="ann-view-name-row">
            <span style={{ fontWeight: 600, fontSize: 14 }}>{announcement.posted_by_name}</span>
            {announcement.posted_by_role && <span className="ann-view-role">{announcement.posted_by_role}</span>}
          </div>
          <div className="ann-view-timestamp">
            {t("Posted {date}", { date: fullDateTime(postedAt) })}
            {announcement.updated_at !== announcement.created_at && ` · ${t("edited {date}", { date: fullDateTime(announcement.updated_at) })}`}
          </div>
        </div>
      </div>

      <div className="ann-view-badges">
        <AnnouncementMarkers isRead={announcement.is_read} priority={announcement.priority} />
        {announcement.is_pinned && <span className="badge badge-warn"><i className="ti ti-pin" /> {t("Pinned")}</span>}
        <span className={`badge ${CAT_BADGE[announcement.category]}`}>{t(CAT_LABEL[announcement.category])}</span>
        <span className="badge badge-neutral">
          <i className={`ti ${announcement.visibility === "all" ? "ti-users" : announcement.visibility === "department" ? "ti-sitemap" : "ti-building"}`} />
          {" "}{audience}
        </span>
      </div>

      <div className="ann-view-title">{announcement.title}</div>
      <div className="ann-view-body">{announcement.body}</div>
      <AnnouncementMedia attachments={announcement.attachments} links={announcement.links} />

      <div className="ann-view-stats">
        <button type="button" className={`ann-view-react-btn${announcement.has_reacted ? " reacted" : ""}`} onClick={() => onToggleReact(announcement)}>
          <i className={`ti ${announcement.has_reacted ? "ti-heart-filled" : "ti-heart"}`} style={{ fontSize: 16 }} />
          {announcement.reactions_count > 0 ? announcement.reactions_count : t("React")}
        </button>
        <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 13, color: "var(--on-variant)" }}>
          <i className="ti ti-eye" style={{ fontSize: 15 }} />
          {t("{count} views", { count: announcement.views_count > 0 ? announcement.views_count : "—" })}
        </span>
      </div>
    </RefModal>
  );
}
