import { describe, expect, it } from "vitest";
import type { Entry } from "@/lib/projects";
import { buildRows, newRow, rowEntries, rowsTotal, taskProblems, weekShortfall, weekSubmittable } from "./timesheetRows";

const entry = (project: string, task: string, hours: string, description = "d"): Entry =>
  ({ id: `${project}-${task}`, project, project_code: project, project_name: project, minutes: Number(hours) * 60,
     hours, description, task });

describe("timesheet task rows", () => {
  it("builds one row per saved entry and an empty row for projects without hours", () => {
    const rows = buildRows(["RH", "ESK"], [entry("RH", "Onboarding", "2"), entry("RH", "Payroll", "2.00")]);
    expect(rows.map(r => [r.project, r.task, r.hours])).toEqual([["RH", "Onboarding", "2"], ["RH", "Payroll", "2"], ["ESK", "", ""]]);
  });

  it("keeps rows saved before tasks existed (no task field)", () => {
    const legacy = { ...entry("RH", "", "8"), task: undefined };
    expect(buildRows(["RH"], [legacy])[0]).toMatchObject({ task: "", hours: "8" });
  });

  it("sends only rows with hours, with the task tidied", () => {
    const rows = [newRow("RH", { task: "  Payroll   dev ", hours: "2", description: " x " }), newRow("ESK")];
    expect(rowEntries(rows)).toEqual([{ project: "RH", task: "Payroll dev", hours: "2", description: "x" }]);
    expect(rowsTotal(rows)).toBe(120);
  });

  it("flags unnamed and duplicate tasks only when a project repeats", () => {
    const a = newRow("RH", { task: "Payroll", hours: "2" });
    const b = newRow("RH", { task: " payroll ", hours: "1" });
    const c = newRow("RH", { task: "", hours: "1" });
    const solo = newRow("ESK", { task: "", hours: "3" });
    const p = taskProblems([a, b, c, solo]);
    expect(p.missing).toEqual([c.key]);
    expect(p.duplicate.sort()).toEqual([a.key, b.key].sort());
    expect(taskProblems([solo])).toEqual({ missing: [], duplicate: [] });
  });
});

describe("weekly hours", () => {
  it("warns by the shortfall against the week's expected hours, never negative", () => {
    expect(weekShortfall({ expected_minutes: 2400, logged_minutes: 2100 })).toBe(300);
    expect(weekShortfall({ expected_minutes: 2400, logged_minutes: 2500 })).toBe(0);
  });

  it("lists the draft / returned days with hours for Submit Week", () => {
    expect(weekSubmittable([
      { date: "a", status: "draft", logged_minutes: 480 }, { date: "b", status: "returned", logged_minutes: 60 },
      { date: "c", status: "submitted", logged_minutes: 480 }, { date: "d", status: "draft", logged_minutes: 0 },
      { date: "e", status: null, logged_minutes: 0 },
    ])).toEqual(["a", "b"]);
  });
});
