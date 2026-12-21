"use client";

// What happens when someone opens an announcement: the view is counted once per browser (never the author's own), and if it is
// unread for them it is marked read on the server, which also clears its bell item, so the bell badge is refreshed right away.

import { useEffect, useRef } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { announceNotificationsChanged } from "@/lib/notificationEvents";
import type { Announcement } from "@/types/announcement";

export function viewKey(id: number): string {
  return `ann_viewed_${id}`;
}

function recordViewOnce(id: number): void {
  const key = viewKey(id);
  try {
    if (localStorage.getItem(key)) return;
  } catch {
    return;
  }
  clientApi.post(API.announcements.view(id))
    .then(() => { try { localStorage.setItem(key, "1"); } catch { /* storage unavailable: it just counts again next time */ } })
    .catch(() => { /* a failed view count must not block reading */ });
}

/** Call with the announcement shown in a detail view (null when none is open). `onRead` runs once it is marked read. */
export function useAnnouncementOpened(announcement: Announcement | null, isOwn: boolean, onRead?: (id: number) => void): void {
  const onReadRef = useRef(onRead);
  useEffect(() => { onReadRef.current = onRead; }, [onRead]);

  const id = announcement?.id ?? null;
  const isUnread = announcement?.is_read === false;

  useEffect(() => {
    if (id !== null && !isOwn) recordViewOnce(id);
  }, [id, isOwn]);

  useEffect(() => {
    if (id === null || !isUnread) return;
    clientApi.post(API.announcements.read(id))
      .then(() => {
        announceNotificationsChanged();
        onReadRef.current?.(id);
      })
      .catch(() => { /* reading still works; it stays marked unread until the next open */ });
  }, [id, isUnread]);
}
