// The create/edit announcement form without any React: its state shape, filling it from a saved announcement, checking it, turning
// it into the request fields, and reading the server's field errors back. The hook (hooks/useAnnouncementForm.ts) holds the state.

import { tr } from "@/lib/i18n/tr";
import { endOfDayIso, joinLocal, splitLocal } from "@/lib/announcementLifecycle";
import type { Category } from "@/lib/announcementCategories";
import type {
  Announcement, AnnouncementAction, AnnouncementPriority, AnnouncementStatus, FormVisibility, Visibility,
} from "@/types/announcement";

export type FormState = {
  title:             string;
  body:              string;
  category:          Category | "";
  visibility:        FormVisibility;
  target_org_unit:   string;
  target_branch:     string;
  is_pinned:         boolean;
  send_email:        boolean;
  notify_in_app:     boolean;
  priority:          AnnouncementPriority;
  /** Local "YYYY-MM-DD" and "HH:MM"; a blank date means "publish now", a future one schedules it. */
  publish_date:      string;
  publish_time:      string;
  /** Local "YYYY-MM-DD"; blank means it never expires. */
  expires_date:      string;
};

export type FormErrors = Partial<Record<keyof FormState, string>>;

/** Which button was pressed: keep as draft, publish/schedule, or (for something already published) just save the edit. */
export type SubmitKind = AnnouncementAction | "save";

// E-mail is opt-in (it reaches inboxes and cannot be taken back); the in-app notification is on by default.
export const EMPTY_FORM: FormState = {
  title: "", body: "", category: "", visibility: "all",
  target_org_unit: "", target_branch: "",
  is_pinned: false, send_email: false, notify_in_app: true, priority: "normal",
  publish_date: "", publish_time: "", expires_date: "",
};

/** Published, expired and archived announcements have gone out: they can be corrected, not re-published or re-targeted. */
export function hasGoneOut(status: AnnouncementStatus | undefined): boolean {
  return status === "published" || status === "expired" || status === "archived";
}

/** The form filled from a saved announcement. `branchField` is what a branch-scoped poster's locked Branch field shows. */
export function formFromAnnouncement(announcement: Announcement, isOrgWide: boolean, branchField: string): FormState {
  const publish = splitLocal(announcement.publish_at);
  return {
    title:           announcement.title,
    body:            announcement.body,
    category:        announcement.category,
    visibility:      announcement.visibility === "department" ? "department" : "all",
    target_org_unit: announcement.target_org_unit ?? "",
    target_branch:   isOrgWide
      ? (announcement.visibility === "branch" && announcement.target_branch ? String(announcement.target_branch) : "")
      : branchField,
    is_pinned:       announcement.is_pinned,
    send_email:      announcement.send_email,
    notify_in_app:   announcement.notify_in_app ?? true,
    priority:        announcement.priority ?? "normal",
    publish_date:    publish.date,
    publish_time:    publish.time,
    expires_date:    splitLocal(announcement.expires_at).date,
  };
}

/** Visibility is derived, not chosen directly: "By Department" always wins (department reach isn't branch-limited); otherwise a
 *  selected Branch narrows it to that branch, and no branch means company-wide. */
export function audienceFields(form: FormState): { visibility: Visibility; target_branch: number | null; target_org_unit: string | null } {
  if (form.visibility === "department") return { visibility: "department", target_org_unit: form.target_org_unit || null, target_branch: null };
  if (form.target_branch) return { visibility: "branch", target_branch: Number(form.target_branch), target_org_unit: null };
  return { visibility: "all", target_branch: null, target_org_unit: null };
}

/** The publish time the form asks for (ISO), or null for "now". */
export function publishAtOf(form: FormState): string | null {
  return joinLocal(form.publish_date, form.publish_time);
}

/** Problems with the form, by field. `openedAtMs` is when the form was opened, standing in for "now". `savedExpiryDate` is the
 *  expiry the announcement already had: left unchanged it is not re-checked, so an expired announcement's text can still be fixed. */
export function validateForm(form: FormState, openedAtMs: number, savedExpiryDate?: string): FormErrors {
  const errors: FormErrors = {};
  if (!form.title.trim()) errors.title = tr("Title is required.");
  if (!form.body.trim()) errors.body = tr("Body is required.");
  if (!form.category) errors.category = tr("Category is required.");
  if (form.visibility === "department" && !form.target_org_unit) errors.target_org_unit = tr("Select an org unit.");
  const expiresAt = form.expires_date === savedExpiryDate ? null : endOfDayIso(form.expires_date);
  if (expiresAt) {
    const publishAt = publishAtOf(form);
    const floor = Math.max(openedAtMs, publishAt ? new Date(publishAt).getTime() : 0);
    if (new Date(expiresAt).getTime() <= floor) errors.expires_date = tr("The expiry must be after the publish date and time.");
  }
  return errors;
}

/** The text fields of the request (files and links are added by buildAnnouncementFormData). Blank values are left out. */
export function requestFields(form: FormState, kind: SubmitKind): Record<string, string | boolean | number | null> {
  return {
    title:         form.title.trim(),
    body:          form.body.trim(),
    category:      form.category,
    ...audienceFields(form),
    is_pinned:     form.is_pinned,
    send_email:    form.send_email,
    notify_in_app: form.notify_in_app,
    priority:      form.priority,
    publish_at:    publishAtOf(form),
    expires_at:    endOfDayIso(form.expires_date),
    action:        kind === "save" ? null : kind,
  };
}

const SERVER_FIELDS: Record<string, keyof FormState> = {
  title: "title", body: "body", category: "category", target_org_unit: "target_org_unit", target_branch: "target_branch",
  publish_at: "publish_date", expires_at: "expires_date", priority: "priority",
};

/** The server's per-field messages ({field: "msg"} or {field: ["msg"]}) mapped onto the form's fields. */
export function serverFieldErrors(data: unknown): FormErrors {
  const errors: FormErrors = {};
  if (!data || typeof data !== "object") return errors;
  for (const [field, value] of Object.entries(data as Record<string, unknown>)) {
    const key = SERVER_FIELDS[field];
    const message = Array.isArray(value) ? value[0] : value;
    if (key && typeof message === "string") errors[key] = message;
  }
  return errors;
}
