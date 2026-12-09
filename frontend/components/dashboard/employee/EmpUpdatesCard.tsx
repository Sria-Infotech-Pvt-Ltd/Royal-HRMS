"use client";

import { useState } from "react";
import Link from "next/link";
import AnnouncementViewModal from "@/components/announcements/AnnouncementViewModal";
import { useToast } from "@/components/ToastProvider";
import { useSharedAnnouncement, useBirthdaysToday } from "@/hooks/useEmployeeDashboard";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";

function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function namesList(names: string[]): string {
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]} and ${names[1]}`;
  return `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
}

// Combines the announcement banner and today's-birthdays banner into one card
// instead of two separately-boxed, differently-colored strips stacked on top
// of each other — same information, one consistent container.
export default function EmpUpdatesCard() {
  const { data: sharedAnnouncement, loading: loadingAnnouncement, refetch: refetchAnnouncement } = useSharedAnnouncement();
  // "No announcement" comes back as an empty object ({}), not null — only a
  // payload with an id is a real announcement.
  const announcement = sharedAnnouncement && "id" in sharedAnnouncement ? sharedAnnouncement : null;
  const { data: birthdayData, loading: loadingBirthdays }    = useBirthdaysToday();

  const [dismissing,            setDismissing]             = useState(false);
  const [birthdayDismissed,     setBirthdayDismissed]      = useState(false);
  // Full announcement opens in a modal on the dashboard (fetched fresh by id).
  const [viewingId,             setViewingId]              = useState<number | null>(null);

  const { showToast } = useToast();

  const birthdaysToday = birthdayData?.birthdays ?? [];

  // × closes this post for this user on the server (persists across refresh,
  // re-login and devices), then the next eligible post — if any — is loaded.
  async function dismissAnnouncement(id: number) {
    setDismissing(true);
    try {
      await clientApi.post(API.announcements.dismiss(id));
      refetchAnnouncement();
    } catch {
      showToast("Couldn't close this announcement. Please try again.", "error");
    } finally {
      setDismissing(false);
    }
  }

  const showAnnouncement = !loadingAnnouncement && !!announcement;
  const showBirthdays    = !loadingBirthdays && birthdaysToday.length > 0 && !birthdayDismissed;

  if (!showAnnouncement && !showBirthdays) {
    return viewingId != null ? <AnnouncementViewModal announcementId={viewingId} onClose={() => setViewingId(null)} /> : null;
  }

  return (
    <div className="card mb-20">
      {showAnnouncement && announcement && (
        <div
          style={{
            display: "flex", alignItems: "flex-start", gap: 12,
            padding: "14px 20px",
            borderBottom: showBirthdays ? "1px solid var(--outline-v)" : undefined,
          }}
        >
          <div style={{ width: 34, height: 34, borderRadius: 8, flexShrink: 0, background: "rgba(30,78,140,0.12)", color: "var(--primary)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 16 }}>
            <i className={announcement.is_pinned ? "ti ti-pin" : "ti ti-speakerphone"} />
          </div>

          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 2 }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: "var(--primary)", letterSpacing: "0.05em", textTransform: "uppercase" }}>
                {announcement.is_pinned ? "Pinned Announcement" : "Latest Announcement"}
              </span>
              {announcement.posted_by && (
                <span style={{ fontSize: 10, color: "var(--on-variant)" }}>
                  {fmtDate(announcement.created_at)} · {announcement.posted_by}
                </span>
              )}
              {announcement.category && announcement.category !== "general" && (
                <span style={{ fontSize: 10, fontWeight: 600, padding: "1px 7px", borderRadius: 10, background: "rgba(30,78,140,0.12)", color: "var(--primary)" }}>
                  {announcement.category.charAt(0).toUpperCase() + announcement.category.slice(1)}
                </span>
              )}
            </div>
            <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>{announcement.title}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 3, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {announcement.body}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
            <button
              type="button"
              onClick={() => setViewingId(announcement.id)}
              aria-haspopup="dialog"
              style={{ background: "none", border: "none", padding: 0, cursor: "pointer", fontFamily: "inherit", fontSize: 12, color: "var(--primary)", fontWeight: 500, whiteSpace: "nowrap" }}
            >
              View <i className="ti ti-arrow-right" style={{ fontSize: 11 }} />
            </button>
            {/* Every announcement this employee may see (all categories, pinned and not). */}
            <Link href="/dashboard/announcements" style={{ fontSize: 12, color: "var(--on-variant)", fontWeight: 500, textDecoration: "none", whiteSpace: "nowrap" }}>
              View all
            </Link>
            <button
              onClick={() => dismissAnnouncement(announcement.id)}
              disabled={dismissing}
              style={{ background: "none", border: "none", cursor: "pointer", color: "var(--on-variant)", fontSize: 14, padding: "2px 4px", lineHeight: 1 }}
              aria-label="Dismiss announcement"
            >
              <i className="ti ti-x" />
            </button>
          </div>
        </div>
      )}

      {showBirthdays && (
        <div style={{ display: "flex", alignItems: "flex-start", gap: 12, padding: "14px 20px" }}>
          <div style={{ width: 34, height: 34, borderRadius: 8, flexShrink: 0, background: "rgba(14,124,134,0.12)", color: "var(--info)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 16 }}>
            <i className="ti ti-cake" />
          </div>

          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--info)", letterSpacing: "0.05em", textTransform: "uppercase", marginBottom: 2 }}>
              {birthdaysToday.length === 1 ? "Birthday Today" : "Birthdays Today"}
            </div>
            <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>
              Today is {namesList(birthdaysToday.map(e => e.full_name))}&apos;s
              {birthdaysToday.length > 1 ? " birthdays" : " birthday"}. Wish them well.
            </div>
          </div>

          <button
            onClick={() => setBirthdayDismissed(true)}
            style={{ background: "none", border: "none", cursor: "pointer", color: "var(--on-variant)", fontSize: 14, padding: "2px 4px", lineHeight: 1, flexShrink: 0 }}
            aria-label="Dismiss birthday banner"
          >
            <i className="ti ti-x" />
          </button>
        </div>
      )}
      {viewingId != null && <AnnouncementViewModal announcementId={viewingId} onClose={() => setViewingId(null)} />}
    </div>
  );
}
