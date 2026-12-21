// Announcement lifecycle helpers shared by the management table, the create/edit form and the cards: priority and status labels
// with their chip colours, the local date/time <-> ISO conversions the form uses, and the message shown after publishing.
// Labels here are English source text; translate them where they are rendered (t(label)).

import { formatDateTime } from "@/lib/formatDate";
import { tr } from "@/lib/i18n/tr";
import type { AnnouncementPriority, AnnouncementStatus, PublishResult } from "@/types/announcement";

export const PRIORITIES: ReadonlyArray<{ value: AnnouncementPriority; label: string }> = [
  { value: "normal",    label: "Normal" },
  { value: "important", label: "Important" },
  { value: "urgent",    label: "Urgent" },
];

export const PRIORITY_LABEL: Record<AnnouncementPriority, string> = { normal: "Normal", important: "Important", urgent: "Urgent" };

/** Chip colour class (with .chip) for each priority. Normal is the plain grey chip. */
export const PRIORITY_CHIP: Record<AnnouncementPriority, string> = { normal: "", important: "warn", urgent: "crit" };

export const STATUS_LABEL: Record<AnnouncementStatus, string> = {
  draft: "Draft", scheduled: "Scheduled", published: "Published", expired: "Expired", archived: "Archived",
};

/** Chip colour class (with .chip) for each status. */
export const STATUS_CHIP: Record<AnnouncementStatus, string> = {
  draft: "brand", scheduled: "info", published: "ok", expired: "warn", archived: "",
};

/** The management list's status filter: everything, then each status. */
export const STATUS_FILTERS: ReadonlyArray<{ value: "" | AnnouncementStatus; label: string }> = [
  { value: "",          label: "All" },
  { value: "draft",     label: "Draft" },
  { value: "scheduled", label: "Scheduled" },
  { value: "published", label: "Published" },
  { value: "expired",   label: "Expired" },
  { value: "archived",  label: "Archived" },
];

const pad = (value: number) => String(value).padStart(2, "0");

/** The local date ("YYYY-MM-DD") and time ("HH:MM") of a timestamp, for the form's date and time fields. Blank when there is none. */
export function splitLocal(iso: string | null | undefined): { date: string; time: string } {
  if (!iso) return { date: "", time: "" };
  const value = new Date(iso);
  if (Number.isNaN(value.getTime())) return { date: "", time: "" };
  return {
    date: `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`,
    time: `${pad(value.getHours())}:${pad(value.getMinutes())}`,
  };
}

/** A local date and time from the form as an ISO timestamp, or null when no date is given. A missing time means 09:00. */
export function joinLocal(date: string, time: string): string | null {
  if (!date) return null;
  const value = new Date(`${date}T${time || "09:00"}:00`);
  return Number.isNaN(value.getTime()) ? null : value.toISOString();
}

/** The expiry chosen as a date: the end of that day, local time. */
export function endOfDayIso(date: string): string | null {
  if (!date) return null;
  const value = new Date(`${date}T23:59:00`);
  return Number.isNaN(value.getTime()) ? null : value.toISOString();
}

/** Whether a timestamp is later than `nowMs` (pass the time the form was opened; the server makes the real decision). */
export function isAfter(iso: string | null, nowMs: number): boolean {
  return iso !== null && new Date(iso).getTime() > nowMs;
}

/** What to tell the person after a publish or schedule request. */
export function publishResultMessage(result: PublishResult): string {
  if (result.status === "scheduled") {
    return tr("Scheduled for {date}.", { date: formatDateTime(result.publish_at) });
  }
  if (!result.changed) return tr("This announcement was already published. Nobody was notified again.");
  return result.recipients === 1
    ? tr("Published to 1 employee.")
    : tr("Published to {count} employees.", { count: result.recipients });
}
