// API shapes for announcements: the feed (GET /announcements/), one announcement, the management list (GET /announcements/manage/)
// and what publishing returns. The feed and detail rows are the same shape.

import type { AnnouncementAttachment, AnnouncementLink } from "@/lib/announcementAttachments";
import type { Category } from "@/lib/announcementCategories";

export type Visibility = "all" | "department" | "branch";
/** The form only chooses between these two; "branch" targeting is derived from the Branch field. */
export type FormVisibility = "all" | "department";

/** Stored statuses, plus "expired": a published announcement past its expiry (derived by the server, never stored). */
export type AnnouncementStatus = "draft" | "scheduled" | "published" | "expired" | "archived";
export type AnnouncementPriority = "normal" | "important" | "urgent";
/** What the create/edit request asks for: keep it as a draft, or publish it (a future publish time schedules it). */
export type AnnouncementAction = "draft" | "publish";

export interface PublishResult {
  status:       AnnouncementStatus;
  /** False when nothing changed (it was already published): a repeat click notifies nobody again. */
  changed:      boolean;
  recipients:   number;
  notified:     number;
  publish_at:   string | null;
  published_at: string | null;
}

export interface Announcement {
  id:                     number;
  title:                  string;
  body:                   string;
  category:               Category;
  visibility:             Visibility;
  target_org_unit:        string | null;
  target_org_unit_name:   string;
  target_branch:          number | null;
  target_branch_name:     string;
  is_pinned:              boolean;
  send_email:             boolean;
  notify_in_app?:         boolean;
  posted_by:              string | null;
  posted_by_name:         string;
  posted_by_role:         string;
  posted_by_photo_url?:   string | null;
  views_count:            number;
  reactions_count:        number;
  has_reacted:            boolean;
  can_edit:               boolean;
  /** Images and PDFs attached to the announcement, and its external links (empty when there are none). */
  attachments?:           AnnouncementAttachment[];
  links?:                 AnnouncementLink[];
  created_at:             string;
  updated_at:             string;
  /** Lifecycle fields. Optional so older payloads (and test fixtures) still type-check. */
  status?:                AnnouncementStatus;
  priority?:              AnnouncementPriority;
  publish_at?:            string | null;
  expires_at?:            string | null;
  published_at?:          string | null;
  published_by_name?:     string;
  archived_at?:           string | null;
  /** False only while it is meant for the viewer and they have not opened it yet. */
  is_read?:               boolean;
  /** Present on the create/update/publish responses. */
  publish_result?:        PublishResult;
}

export interface PageMeta {
  count:           number;
  /** How many posts match the category / search / pinned / unread options (count is the whole feed). Absent from older servers. */
  filtered_count?: number;
  page:            number;
  page_size:       number;
  total_pages:     number;
  pinned_count:    number;
  /** How many announcements meant for the viewer they have not read yet. */
  unread_count?:   number;
  total_reactions: number;
  total_views:     number;
  results:         Announcement[];
}

export interface ManageRow {
  id:                number;
  title:             string;
  category:          Category;
  priority:          AnnouncementPriority;
  status:            AnnouncementStatus;
  visibility:        Visibility;
  /** "All Employees", or the org unit / branch name. */
  audience_label:    string;
  target_org_unit:   string | null;
  target_branch:     number | null;
  is_pinned:         boolean;
  posted_by_name:    string;
  published_by_name: string;
  publish_at:        string | null;
  published_at:      string | null;
  expires_at:        string | null;
  archived_at:       string | null;
  created_at:        string;
  updated_at:        string;
  recipients:        number;
  read:              number;
  unread:            number;
  can_edit:          boolean;
  can_publish:       boolean;
  can_archive:       boolean;
  can_delete:        boolean;
}

export type StatusCounts = Record<AnnouncementStatus | "all", number>;

export interface ManagePage {
  count:         number;
  page:          number;
  page_size:     number;
  total_pages:   number;
  results:       ManageRow[];
  status_counts: StatusCounts;
}

export interface ReadResult {
  id:                        number;
  is_read:                   boolean;
  unread_count:              number;
  notification_unread_count: number;
}

export interface Branch { id: number; branch_name: string; branch_code: string }
