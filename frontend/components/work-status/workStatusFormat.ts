import type { WorkStatusAssignment, WorkStatusChange, WorkStatusTask } from "@/types/workStatus";
import { formatDate, formatDateTime } from "@/lib/formatDate";

export const STATUS_BADGE: Record<string, string> = {
  active:    "badge badge-success",
  completed: "badge badge-neutral",
  on_hold:   "badge badge-warn",
  removed:   "badge badge-error",
};

export const TASK_BADGE: Record<string, string> = {
  in_progress: "badge badge-info",
  completed:   "badge badge-success",
  on_hold:     "badge badge-warn",
};

export const TASK_ICON: Record<string, string> = {
  planned:     "ti-circle-dashed",
  in_progress: "ti-progress",
  completed:   "ti-circle-check",
  on_hold:     "ti-player-pause",
};

const SOURCE_LABEL: Record<string, string> = {
  webhook:   "Pushed by Project Budgeting",
  pull:      "Pulled from Project Budgeting",
  reconcile: "Scheduled sync",
};

const EVENT_LABEL: Record<string, string> = {
  created:           "Assigned",
  updated:           "Updated",
  ended:             "Ended",
  auto_closed:       "Closed automatically (moved to a new project)",
  removed_in_source: "Removed in Project Budgeting",
  restored:          "Restored",
};

export function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  return formatDate(iso);
}

export function fmtDateTime(iso: string | null): string {
  if (!iso) return "Never";
  return formatDateTime(iso);
}

/** `iso` is a plain date ("2026-12-30"), compared with the viewer's own calendar day. */
export function isDueToday(iso: string | null, now: Date = new Date()): boolean {
  return iso !== null && formatDate(iso) === formatDate(now);
}

export function endLabel(assignment: WorkStatusAssignment): string {
  return assignment.end_date ? fmtDate(assignment.end_date) : assignment.is_ongoing ? "Ongoing" : "—";
}

export function statusLabel(assignment: WorkStatusAssignment): string {
  return assignment.assignment_status_display || assignment.assignment_status || "—";
}

/** Project Budgeting's own label, else its raw value made readable ("in_progress" reads "In progress"). */
export function taskStatusLabel(task: WorkStatusTask): string {
  const text = task.task_status_display || task.task_status.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function changeLabel(change: WorkStatusChange | null): string {
  if (!change) return "—";
  const what = EVENT_LABEL[change.event_type] ?? change.event_type;
  const how  = SOURCE_LABEL[change.source] ?? change.source;
  return `${what} · ${how} · ${fmtDate(change.at)}`;
}
