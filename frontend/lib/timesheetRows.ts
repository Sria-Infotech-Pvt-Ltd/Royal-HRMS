// My Timesheet — task rows (several tasks under one project in a day) and the weekly-hours
// warning. Pure helpers; the backend (apps/hrms/views/projects.py → clean_entries /
// submit_week) validates everything again.

import { parseHours, type Entry } from "@/lib/projects";

export interface TaskRow { key: string; project: string; task: string; hours: string; description: string }

let seq = 0;
export const newRow = (project: string, init?: Partial<TaskRow>): TaskRow =>
  ({ key: `r${++seq}`, project, task: "", hours: "", description: "", ...init });

/** One row per saved entry (in saved order), and one empty row for each project without any. */
export function buildRows(projectIds: string[], entries: Entry[]): TaskRow[] {
  const rows: TaskRow[] = [];
  for (const id of projectIds) {
    const saved = entries.filter(e => e.project === id);
    if (saved.length) {
      for (const e of saved) rows.push(newRow(id, { task: e.task ?? "", hours: String(Number(e.hours)), description: e.description }));
    } else {
      rows.push(newRow(id));
    }
  }
  return rows;
}

const norm = (task: string) => task.trim().split(/\s+/).filter(Boolean).join(" ");

/** The save payload: rows with hours only. */
export function rowEntries(rows: TaskRow[]) {
  return rows.filter(r => r.hours.trim())
    .map(r => ({ project: r.project, task: norm(r.task), hours: r.hours.trim(), description: r.description.trim() }));
}

/**
 * Row keys with a task problem, same rules as the backend: when a project has more than one
 * row with hours, each needs a task, and a project's tasks must differ (case-insensitive).
 */
export function taskProblems(rows: TaskRow[]): { missing: string[]; duplicate: string[] } {
  const filled = rows.filter(r => r.hours.trim());
  const count = new Map<string, number>();
  for (const r of filled) count.set(r.project, (count.get(r.project) ?? 0) + 1);
  const missing = filled.filter(r => (count.get(r.project) ?? 0) > 1 && !norm(r.task)).map(r => r.key);
  const seen = new Map<string, string>();
  const duplicate: string[] = [];
  for (const r of filled) {
    const id = `${r.project}|${norm(r.task).toLowerCase()}`;
    if (seen.has(id)) duplicate.push(r.key, seen.get(id)!);
    else seen.set(id, r.key);
  }
  return { missing, duplicate: [...new Set(duplicate)] };
}

export const rowsTotal = (rows: TaskRow[]) => rows.reduce((s, r) => s + (parseHours(r.hours) ?? 0), 0);

/**
 * Weekly hours shown against the week's expected hours as the existing week summary gives
 * them (its own treatment of holidays / weekly offs / leave is used unchanged). Warning only:
 * nothing is blocked.
 */
export function weekShortfall(week: { expected_minutes: number; logged_minutes: number }): number {
  return Math.max(week.expected_minutes - week.logged_minutes, 0);
}

/** Days of the week Submit Week would send: draft / returned days with hours. */
export function weekSubmittable(days: { date: string; status: string | null; logged_minutes: number }[]): string[] {
  return days.filter(d => (d.status === "draft" || d.status === "returned") && d.logged_minutes > 0).map(d => d.date);
}
