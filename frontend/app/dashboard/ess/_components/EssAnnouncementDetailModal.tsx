"use client";

// Read-only detail view of one announcement for the employee workspace, with its pictures, PDFs and links. Opening it counts the
// view (once per browser) and marks it read, which also clears its bell item (useAnnouncementOpened).

import RefModal from "@/components/employees/RefModal";
import { useAnnouncementOpened } from "@/hooks/useAnnouncementOpened";
import { useT } from "@/hooks/useI18n";
import AnnouncementMarkers from "../../announcements/AnnouncementMarkers";
import AnnouncementMedia from "../../announcements/AnnouncementMedia";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { avatarColor, fullDateTime, CAT_BADGE, CAT_LABEL, type Announcement } from "../../announcements/_data";

interface Props {
  announcement: Announcement;
  /** Whether the signed-in person wrote it (an author's own opens are not counted as views). */
  isOwn: boolean;
  onToggleReact: (announcement: Announcement) => void;
  onClose: () => void;
  /** Called once the server has recorded that it was read. */
  onRead?: (id: number) => void;
}

export default function EssAnnouncementDetailModal({ announcement, isOwn, onToggleReact, onClose, onRead }: Props) {
  const t = useT();
  useAnnouncementOpened(announcement, isOwn, onRead);
  const avatar = avatarColor(announcement.posted_by_name);

  const audience = announcement.visibility === "all"
    ? t("All Employees")
    : announcement.visibility === "department" ? announcement.target_org_unit_name : announcement.target_branch_name;

  return (
    <RefModal
      title={t("Announcement")} accent={t("details")}
      onClose={onClose}
      actions={<button type="button" className="rvbtn pri" onClick={onClose}>{t("Close")}</button>}
    >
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
          <div className="ann-view-timestamp">{t("Posted {date}", { date: fullDateTime(announcement.published_at ?? announcement.created_at) })}</div>
        </div>
      </div>

      <div className="ann-view-badges">
        <AnnouncementMarkers isRead={announcement.is_read} priority={announcement.priority} />
        {announcement.is_pinned && <span className="badge badge-warn"><i className="ti ti-pin" /> {t("Pinned")}</span>}
        <span className={`badge ${CAT_BADGE[announcement.category]}`}>{t(CAT_LABEL[announcement.category])}</span>
        <span className="badge badge-neutral"><i className="ti ti-users" /> {audience}</span>
      </div>

      <div className="ann-view-title">{announcement.title}</div>
      <div className="ann-view-body">{announcement.body}</div>
      <AnnouncementMedia attachments={announcement.attachments} links={announcement.links} />

      <div className="ann-view-stats">
        <button
          type="button"
          className={`ann-view-react-btn${announcement.has_reacted ? " reacted" : ""}`}
          onClick={() => onToggleReact(announcement)}
        >
          <i className={`ti ${announcement.has_reacted ? "ti-heart-filled" : "ti-heart"}`} style={{ fontSize: 16 }} />
          {announcement.reactions_count > 0 ? announcement.reactions_count : t("React")}
        </button>
      </div>
    </RefModal>
  );
}
