"use client";

// The announcement management list (GET /announcements/manage/) and its row actions: publish a draft, archive a published one,
// delete a draft or scheduled one, and load the full announcement for editing. Each action allows one request at a time.

import { useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";
import { publishResultMessage } from "@/lib/announcementLifecycle";
import type { Announcement, AnnouncementStatus, ManagePage } from "@/types/announcement";

export type ManageAction = "publish" | "archive" | "delete";

export interface ActionOutcome {
  ok:      boolean;
  message: string;
}

/** `enabled` is false for people who cannot manage announcements: nothing is requested then. */
export function useAnnouncementManage(enabled: boolean) {
  const [status, setStatusFilter] = useState<"" | AnnouncementStatus>("");
  const [page, setPage] = useState(1);
  const [busyId, setBusyId] = useState<number | null>(null);
  const isBusy = useRef(false);

  const url = enabled ? `${API.announcements.manage}?page=${page}${status ? `&status=${status}` : ""}` : null;
  const { data, loading, error, refetch } = useFetch<ManagePage>(url);

  function setStatus(next: "" | AnnouncementStatus) {
    setStatusFilter(next);
    setPage(1);
  }

  async function run(action: ManageAction, id: number): Promise<ActionOutcome> {
    if (isBusy.current) return { ok: false, message: "" };
    isBusy.current = true;
    setBusyId(id);
    try {
      if (action === "delete") {
        await clientApi.delete(API.announcements.detail(id));
        return { ok: true, message: tr("Draft deleted.") };
      }
      const response = await clientApi.post(action === "publish" ? API.announcements.publish(id) : API.announcements.archive(id));
      // The envelope's data is the announcement (types/announcement.ts), with publish_result after a publish.
      const saved = (response.data?.data ?? null) as Announcement | null;
      if (action === "publish" && saved?.publish_result) return { ok: true, message: publishResultMessage(saved.publish_result) };
      return { ok: true, message: action === "publish" ? tr("Announcement published.") : tr("Announcement archived.") };
    } catch (caught: unknown) {
      return { ok: false, message: (caught as { message?: string }).message ?? tr("Something went wrong. Please try again.") };
    } finally {
      isBusy.current = false;
      setBusyId(null);
      refetch();
    }
  }

  /** The full announcement (body, attachments, links) for the edit form; the list rows carry only a summary. */
  async function loadForEdit(id: number): Promise<Announcement | null> {
    try {
      const response = await clientApi.get(API.announcements.detail(id));
      return (response.data?.data ?? null) as Announcement | null;   // the envelope's data is the announcement
    } catch {
      return null;
    }
  }

  return { data, loading, error, refetch, status, setStatus, page, setPage, busyId, run, loadForEdit };
}
