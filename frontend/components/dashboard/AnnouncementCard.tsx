"use client";

import { useState } from "react";
import AnnouncementViewModal from "@/components/announcements/AnnouncementViewModal";
import { useToast } from "@/components/ToastProvider";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { AnnouncementData } from "@/types/dashboard";

function formatDate(raw: string | undefined): string {
  if (!raw) return "";
  const d = new Date(raw);
  if (isNaN(d.getTime())) return raw;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function resolveAuthor(data: AnnouncementData): string {
  if (!data.created_by) return data.author ?? "";
  if (typeof data.created_by === "string") return data.created_by;
  return data.created_by.name ?? "";
}

export default function AnnouncementCard() {
  const { data, loading, refetch } = useFetch<AnnouncementData>(API.employeeDashboard.announcement);
  const [viewing, setViewing] = useState(false);
  const [dismissing, setDismissing] = useState(false);
  const { showToast } = useToast();

  const isValidAnnouncement =
    data !== null &&
    typeof data === "object" &&
    "title" in data;

  const announcement = isValidAnnouncement ? data : null;
  const body = announcement?.body ?? announcement?.content ?? "";
  const dateStr = formatDate(announcement?.created_at ?? announcement?.posted_on);
  const author = announcement ? resolveAuthor(announcement) : "";

  // × hides this post on the user's dashboards (stored server-side, so it
  // stays hidden after refresh / re-login / on other devices); the next
  // eligible post is then fetched. It stays in the Announcements module.
  async function dismiss() {
    if (!announcement) return;
    setDismissing(true);
    try {
      await clientApi.post(API.announcements.dismiss(announcement.id));
      refetch();
    } catch {
      showToast("Couldn't close this announcement. Please try again.", "error");
    } finally {
      setDismissing(false);
    }
  }

  // Nothing to show (none posted, all expired or closed): no card, no gap.
  if (!loading && !announcement) {
    return null;
  }

  return (
    <div className="card mb-16">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-speakerphone" /> Latest Announcement</div>
        {!loading && announcement && (
          <div style={{ display: "flex", gap: 4 }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setViewing(true)} aria-haspopup="dialog">
              <i className="ti ti-eye" /> View
            </button>
            <a href="/dashboard/announcements" className="btn btn-ghost btn-sm">
              All <i className="ti ti-arrow-right" style={{ fontSize: 11, marginLeft: 3 }} />
            </a>
            <button type="button" className="btn btn-ghost btn-sm" onClick={dismiss} disabled={dismissing}
              aria-label="Close announcement" title="Close">
              <i className="ti ti-x" />
            </button>
          </div>
        )}
      </div>

      {loading ? (
        <div style={{ padding: "24px 20px", display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: "var(--on-variant)" }}>
          <i className="ti ti-loader-2 spin" style={{ color: "var(--primary)" }} /> Loading…
        </div>
      ) : !announcement ? null : (
        <div style={{ padding: "16px 20px" }}>
          {announcement.category && (
            <span style={{
              display: "inline-block", fontSize: 10, fontWeight: 700,
              padding: "2px 8px", borderRadius: 4, marginBottom: 8,
              background: "rgba(30,78,140,0.10)", color: "var(--primary)",
              letterSpacing: "0.05em", textTransform: "uppercase",
            }}>
              {announcement.category}
            </span>
          )}
          <div style={{ fontSize: 14, fontWeight: 700, color: "var(--on-bg)", lineHeight: 1.4, marginBottom: 8 }}>
            {announcement.title}
          </div>
          <div style={{ fontSize: 12, color: "var(--on-variant)", lineHeight: 1.6, marginBottom: 12 }}>
            {body}
          </div>
          {(dateStr || author) && (
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 11, color: "var(--on-variant)" }}>
              {author && (
                <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
                  <i className="ti ti-user" style={{ fontSize: 10 }} />{author}
                </span>
              )}
              {dateStr && author && <span style={{ opacity: 0.4 }}>·</span>}
              {dateStr && (
                <span style={{ display: "flex", alignItems: "center", gap: 4 }}>
                  <i className="ti ti-calendar" style={{ fontSize: 10 }} />{dateStr}
                </span>
              )}
            </div>
          )}
        </div>
      )}
      {viewing && announcement && <AnnouncementViewModal announcementId={announcement.id} onClose={() => setViewing(false)} />}
    </div>
  );
}
