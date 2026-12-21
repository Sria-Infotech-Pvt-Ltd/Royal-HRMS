"use client";

// The announcement feed for the Announcements page: one page of live announcements with the current filters, likes that show at
// once (and roll back if the server refuses), and read state updated locally when an announcement is opened.

import { useCallback, useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { buildListParams, type ListFilters } from "@/app/dashboard/announcements/_filters";
import type { Announcement, PageMeta } from "@/types/announcement";

type Override = Partial<Pick<Announcement, "has_reacted" | "reactions_count" | "is_read">>;

export function useAnnouncementFeed(filters: ListFilters, page: number, extraParams: Record<string, string> = {}) {
  const query = new URLSearchParams({ ...buildListParams(filters, page), ...extraParams }).toString();
  const { data, loading, error, refetch } = useFetch<PageMeta>(`${API.announcements.list}?${query}`);
  const [overrides, setOverrides] = useState<Record<number, Override>>({});

  const meta = useMemo<PageMeta | null>(() => {
    if (!data) return null;
    const readNow = data.results.filter(item => item.is_read === false && overrides[item.id]?.is_read).length;
    return {
      ...data,
      unread_count: data.unread_count !== undefined ? Math.max(0, data.unread_count - readNow) : undefined,
      results: data.results.map(item => ({ ...item, ...overrides[item.id] })),
    };
  }, [data, overrides]);

  const reload = useCallback(() => {
    setOverrides({});
    refetch();
  }, [refetch]);

  const toggleReact = useCallback(async (announcement: Announcement) => {
    const current = { ...announcement, ...overrides[announcement.id] };
    const delta = current.has_reacted ? -1 : 1;
    setOverrides(previous => ({
      ...previous,
      [announcement.id]: { ...previous[announcement.id], has_reacted: !current.has_reacted, reactions_count: Math.max(0, current.reactions_count + delta) },
    }));
    try {
      await clientApi.post(API.announcements.react(announcement.id));
    } catch {
      setOverrides(previous => ({ ...previous, [announcement.id]: { ...previous[announcement.id], has_reacted: current.has_reacted, reactions_count: current.reactions_count } }));
    }
  }, [overrides]);

  /** Shows an opened announcement as read straight away (the server was told by useAnnouncementOpened). */
  const markReadLocally = useCallback((id: number) => {
    setOverrides(previous => ({ ...previous, [id]: { ...previous[id], is_read: true } }));
  }, []);

  return { meta, loading, error, reload, toggleReact, markReadLocally };
}
