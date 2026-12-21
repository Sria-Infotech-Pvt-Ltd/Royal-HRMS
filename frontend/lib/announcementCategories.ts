// The announcement types, in one place: the Announcements page, the employee workspace tab, the cards and the dashboard all read this.
// The value is what the server stores and never changes once published; only the label people read can be renamed.
// Keep this list in step with Announcement.CATEGORY_CHOICES in backend/apps/announcements/models.py (a test checks that).

export type Category =
  | "general" | "policy" | "event" | "celebration" | "holiday" | "payroll" | "urgent" | "important_update" | "emergency"

export interface CategoryOption { value: Category; label: string }

export const CATEGORIES: ReadonlyArray<CategoryOption> = [
  { value: "general",          label: "General Announcement" },
  { value: "policy",           label: "Company Policy"       },
  { value: "event",            label: "Company Event"        },
  { value: "celebration",      label: "Celebration"          },
  { value: "holiday",          label: "Holiday Notice"       },
  { value: "payroll",          label: "Payroll & Benefits"   },
  { value: "urgent",           label: "Urgent"               },
  { value: "important_update", label: "Important Update"     },
  { value: "emergency",        label: "Emergency Notice"     },
]

/** The category pills: everything, then each type. */
export const FILTERS: ReadonlyArray<{ value: "" | Category; label: string }> = [
  { value: "", label: "All Posts" },
  ...CATEGORIES,
]

export const CAT_LABEL: Record<Category, string> = Object.fromEntries(
  CATEGORIES.map(option => [option.value, option.label]),
) as Record<Category, string>   // safe: built from CATEGORIES, which lists every Category exactly once (a test checks it)

/** The badge colour for each type (see .badge-* in globals.css). Urgent and Emergency are red so they stand out from routine posts. */
export const CAT_BADGE: Record<Category, string> = {
  general:          "badge-info",
  policy:           "badge-warn",
  event:            "badge-success",
  celebration:      "badge-primary",
  holiday:          "badge-neutral",
  payroll:          "badge-teal",
  urgent:           "badge-error",
  important_update: "badge-warn",
  emergency:        "badge-error",
}

/** The label for a category word as it arrives from the server; an unknown word is shown as it is rather than hidden. */
export function categoryLabel(value: string): string {
  return CATEGORIES.find(option => option.value === value)?.label ?? value
}
