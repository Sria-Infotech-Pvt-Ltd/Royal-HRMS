// Pure types/constants/helpers for the Announcements page — no component
// state, safe to import from anywhere.

import { formatDate, formatDateTime } from "@/lib/formatDate";
import { tr } from "@/lib/i18n/tr";
import type { FormVisibility } from "@/types/announcement";

// The types, their labels, pills and badge colours live in one shared file; re-exported so existing imports from here still work.
export { CATEGORIES, FILTERS, CAT_BADGE, CAT_LABEL, type Category } from "@/lib/announcementCategories";
// The API shapes live in types/announcement.ts and the form in lib/announcementForm.ts; re-exported for existing imports.
export type { Announcement, Branch, FormVisibility, PageMeta, Visibility } from "@/types/announcement";
export { EMPTY_FORM, type FormErrors, type FormState } from "@/lib/announcementForm";

// ─── Constants ────────────────────────────────────────────────────────────────

export const VISIBILITY_OPTIONS: { value: FormVisibility; label: string }[] = [
  { value: "all",        label: "All Employees" },
  { value: "department", label: "By Department" },
];

// ─── Helpers ──────────────────────────────────────────────────────────────────

export function initials(name: string): string {
  return name.split(" ").filter(Boolean).slice(0, 2).map(w => w[0]?.toUpperCase() ?? "").join("");
}

export function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1)  return tr("Just now");
  if (mins < 60) return tr("{count}m ago", { count: mins });
  const hrs = Math.floor(mins / 60);
  if (hrs < 24)  return tr("{count}h ago", { count: hrs });
  const days = Math.floor(hrs / 24);
  if (days < 7)  return tr("{count}d ago", { count: days });
  return formatDate(iso);
}

export function fullDateTime(iso: string): string {
  return formatDateTime(iso);
}

const AVATAR_COLORS = [
  { bg: "rgba(124,58,237,0.15)",  color: "#7c3aed" },
  { bg: "rgba(37,99,235,0.15)", color: "#2563eb" },
  { bg: "rgba(23,144,90,0.15)", color: "#17905a" },
  { bg: "rgba(162,98,12,0.15)", color: "#a2620c" },
];
export function avatarColor(name: string) {
  return AVATAR_COLORS[name.charCodeAt(0) % AVATAR_COLORS.length];
}
