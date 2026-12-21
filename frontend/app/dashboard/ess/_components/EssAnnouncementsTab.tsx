"use client";

// Announcements for the employee workspace: everything visible to this person, newest and pinned first, filterable by category
// and by "Unread", opening in a read-only detail view. Posting and editing stay on the management page; nothing here changes an
// announcement except the reader's own like and their read state.

import { useEffect, useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { getStoredUser } from "@/lib/auth";
import AnnouncementCard from "../../announcements/AnnouncementCard";
import { FILTERS, type Announcement, type PageMeta } from "../../announcements/_data";
import EssAnnouncementDetailModal from "./EssAnnouncementDetailModal";
import { useT } from "@/hooks/useI18n";

interface Props {
  /** An announcement to open straight away, e.g. from its bell notification. */
  openAnnouncementId?: number | null;
}

type Override = Partial<Pick<Announcement, "has_reacted" | "reactions_count" | "is_read">>;

const PAGE_SIZE = 10;

function noop() { /* employees cannot edit or archive from this tab */ }

export default function EssAnnouncementsTab({ openAnnouncementId = null }: Props) {
  const t = useT();
  const [category, setCategory] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(openAnnouncementId);
  const [overrides, setOverrides] = useState<Record<number, Override>>({});

  const listUrl = `${API.announcements.list}?page=${page}&page_size=${PAGE_SIZE}${category ? `&category=${category}` : ""}${unreadOnly ? "&unread=1" : ""}`;
  const { data: meta, loading, error, refetch } = useFetch<PageMeta>(listUrl);

  // The linked announcement may not be on the current page (or may be older than the list shows): fetch it by id.
  const { data: linked } = useFetch<Announcement>(openId ? API.announcements.detail(openId) : null);

  useEffect(() => { setOpenId(openAnnouncementId); }, [openAnnouncementId]);

  const currentUserId = useMemo(() => getStoredUser()?.userId ?? null, []);

  function withOverride(announcement: Announcement): Announcement {
    // Employees never get edit/archive controls here, whatever the server says about the poster's rights.
    return { ...announcement, can_edit: false, ...(overrides[announcement.id] ?? {}) };
  }

  function override(id: number, change: Override) {
    setOverrides(previous => ({ ...previous, [id]: { ...previous[id], ...change } }));
  }

  async function toggleReact(announcement: Announcement) {
    const current = withOverride(announcement);
    const delta = current.has_reacted ? -1 : 1;
    override(announcement.id, { has_reacted: !current.has_reacted, reactions_count: Math.max(0, current.reactions_count + delta) });
    try {
      await clientApi.post(API.announcements.react(announcement.id));
    } catch {
      override(announcement.id, { has_reacted: current.has_reacted, reactions_count: current.reactions_count });
    }
  }

  const results = (meta?.results ?? []).map(withOverride);
  const readHere = (meta?.results ?? []).filter(item => item.is_read === false && overrides[item.id]?.is_read).length;
  const unreadCount = Math.max(0, (meta?.unread_count ?? 0) - readHere);
  const opened = openId
    ? (results.find(a => a.id === openId) ?? (linked && linked.id === openId ? withOverride(linked) : null))
    : null;

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Announcements")}</div>
          <div className="page-sub">{t("Company news, policy updates and celebrations meant for you")}</div>
        </div>
      </div>

      <div className="ann-filter-bar">
        <button
          type="button"
          aria-pressed={unreadOnly}
          onClick={() => { setUnreadOnly(!unreadOnly); setPage(1); }}
          className={`btn ${unreadOnly ? "btn-filled" : "btn-ghost"}`}
        >
          <i className="ti ti-point-filled" aria-hidden="true" /> {t("Unread")}{meta?.unread_count !== undefined ? ` (${unreadCount})` : ""}
        </button>
        {FILTERS.map(filter => (
          <button
            key={filter.value}
            type="button"
            onClick={() => { setCategory(filter.value); setPage(1); }}
            className={`btn ${category === filter.value ? "btn-filled" : "btn-ghost"}`}
            suppressHydrationWarning
          >
            {t(filter.label)}
          </button>
        ))}
      </div>

      {error && (
        <div className="alert alert-error mb-16">
          <i className="ti ti-alert-circle" /> {error}{" "}
          <button className="btn btn-ghost btn-sm" onClick={refetch} suppressHydrationWarning>{t("Retry")}</button>
        </div>
      )}

      {loading && !meta && (
        <div style={{ display: "flex", justifyContent: "center", padding: 60, color: "var(--on-variant)" }}>
          <i className="ti ti-loader-2" style={{ fontSize: 28, animation: "spin 1s linear infinite" }} />
        </div>
      )}

      {meta && results.length === 0 && (
        <div className="empty-state">
          <i className="ti ti-speakerphone" />
          <h3>{t("No announcements")}</h3>
          <p>{unreadOnly ? t("You have read every announcement.") : category ? t("Nothing in this category right now.") : t("You are all caught up.")}</p>
        </div>
      )}

      {results.length > 0 && (
        // Several narrower cards per row on wide screens, one per row on phones, instead of one card stretched edge to edge.
        <div
          className="ann-cards-list"
          style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 360px), 1fr))", alignItems: "start" }}
        >
          {results.map(announcement => (
            <AnnouncementCard
              key={announcement.id}
              ann={announcement}
              onOpen={selected => setOpenId(selected.id)}
              onEdit={noop}
              onArchive={noop}
              onToggleReact={toggleReact}
            />
          ))}
        </div>
      )}

      {meta && meta.total_pages > 1 && (
        <div className="ann-pagination">
          <span className="ann-pagination-info">{t("Page {page} of {total}", { page: meta.page, total: meta.total_pages })}</span>
          <div className="ann-page-btns">
            <button className="btn btn-ghost btn-sm" disabled={meta.page <= 1} onClick={() => setPage(p => p - 1)} suppressHydrationWarning>
              <i className="ti ti-chevron-left" /> {t("Prev")}
            </button>
            <button className="btn btn-ghost btn-sm" disabled={meta.page >= meta.total_pages} onClick={() => setPage(p => p + 1)} suppressHydrationWarning>
              {t("Next")} <i className="ti ti-chevron-right" />
            </button>
          </div>
        </div>
      )}

      {opened && (
        <EssAnnouncementDetailModal
          announcement={opened}
          isOwn={opened.posted_by === currentUserId}
          onToggleReact={toggleReact}
          onRead={id => override(id, { is_read: true })}
          onClose={() => setOpenId(null)}
        />
      )}
    </div>
  );
}
