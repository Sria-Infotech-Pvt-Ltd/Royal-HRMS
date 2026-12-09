// Dashboard "View" → full announcement modal. The post is always fetched from
// GET /announcements/<id>/, which applies the same audience rules as the
// Announcements list, so a post the user may not see comes back as 404.

export interface AnnouncementDetail {
  id: number;
  title: string;
  body: string;
  category: string;
  visibility: "all" | "department" | "branch" | string;
  target_department_name: string | null;
  target_branch_name: string | null;
  is_pinned: boolean;
  posted_by_name: string;
  posted_by_role: string;
  created_at: string;
  updated_at: string;
}

export type ViewState =
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "error"; message: string }
  | { kind: "ready"; ann: AnnouncementDetail };

export function viewState(
  data: AnnouncementDetail | null, loading: boolean, error: string | null, status: number | null,
): ViewState {
  if (loading && !data) return { kind: "loading" };
  // 403/404: deleted, or not meant for this user — say so without revealing anything.
  if (status === 404 || status === 403) return { kind: "unavailable" };
  if (error) return { kind: "error", message: "Couldn't load this announcement. Please try again." };
  if (!data) return { kind: "loading" };
  return { kind: "ready", ann: data };
}

export function audienceLabel(a: Pick<AnnouncementDetail, "visibility" | "target_branch_name" | "target_department_name">): string {
  if (a.visibility === "branch") return a.target_branch_name ? `Branch: ${a.target_branch_name}` : "Branch";
  if (a.visibility === "department") return a.target_department_name ? `Department: ${a.target_department_name}` : "Department";
  return "All employees";
}

export function categoryLabel(category: string): string {
  return category ? category.charAt(0).toUpperCase() + category.slice(1) : "";
}

// ─── Dashboard visibility dates ──────────────────────────────────────────────
// Events / celebrations take an "Event End Date" (shown on dashboards through
// the following day); every other category takes "Show on Dashboard Until"
// (shown through that day). Both are optional; blank = no automatic expiry.

export type DashboardDateField = "event_end_date" | "expiry_date";

export function dashboardDateField(category: string): DashboardDateField {
  return category === "event" || category === "celebration" ? "event_end_date" : "expiry_date";
}

export function dashboardDateLabel(category: string): string {
  return dashboardDateField(category) === "event_end_date" ? "Event End Date" : "Show on Dashboard Until";
}

/** YYYY-MM-DD of a Date in the browser's local calendar. */
export function isoDay(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** Error text when the date is before the posting day (YYYY-MM-DD strings compare lexically). */
export function dashboardDateError(value: string, category: string, postedOn: string): string | undefined {
  if (!value) return undefined;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return "Enter a valid date.";
  if (value < postedOn) return `${dashboardDateLabel(category)} cannot be before the posting date.`;
  return undefined;
}

/** API payload for the two date fields: only the one matching the category is sent. */
export function dashboardDatePayload(value: string, category: string): Record<DashboardDateField, string | null> {
  const field = dashboardDateField(category);
  return {
    event_end_date: field === "event_end_date" && value ? value : null,
    expiry_date:    field === "expiry_date" && value ? value : null,
  };
}
