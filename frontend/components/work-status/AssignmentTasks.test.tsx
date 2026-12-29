// @vitest-environment jsdom
// What Project Budgeting says about one assignment: the project, its description, and how far its tasks are. The tasks themselves are
// tested in WorkTasksCard.test.tsx.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WorkStatusAssignment, WorkStatusResponse, WorkStatusTask } from "@/types/workStatus";

const server = vi.hoisted(() => ({ data: null as unknown }));
vi.mock("@/hooks/useWorkStatus", () => ({ useWorkStatus: () => ({ data: server.data, loading: false, error: null, status: 200, refetch: vi.fn() }) }));
vi.mock("./WorkTasksCard", () => ({ default: () => null }));

import HomeProjectsPanel from "@/app/dashboard/ess/_components/HomeProjectsPanel";
import WorkStatusPanel from "./WorkStatusPanel";

const task = (id: number, over: Partial<WorkStatusTask> = {}): WorkStatusTask => ({
  task_id: String(id), task_name: `Task ${id}`, task_status: "in_progress", task_status_display: "In Progress", progress_percent: 40, due_date: "2027-01-15", ...over,
});
const assignment = (over: Partial<WorkStatusAssignment> = {}): WorkStatusAssignment => ({
  assignment_id: 1, project_id: 12, project_code: "", project_name: "Client Portal", project_status: "active", project_status_display: "Active", milestone_name: "Phase 1",
  role: "", allocation_percent: null, start_date: "2026-12-01", end_date: null, is_ongoing: true, assignment_status: "active", assignment_status_display: "Active",
  is_current: true, last_change: null, change_log: [], tasks: [task(1)], ...over,
});
const answer = (all: WorkStatusAssignment[]): WorkStatusResponse => ({
  employee_id: "10000001", employee_name: "Esha Employee", employee_is_active: true, managed_in: "Project Budgeting", is_read_only: true, last_synced_at: null,
  current: all.filter(one => one.is_current), conflicts: [], history: { count: all.length, page: 1, page_size: 20, total_pages: 1, results: all },
});

afterEach(cleanup);

describe("tasks from Project Budgeting", () => {
  it("shows how many tasks of the current project are done, on Home as well", () => {
    server.data = answer([assignment({ tasks: [task(1), task(2, { task_status: "completed" }), task(3), task(4)] })]);
    const { unmount } = render(<WorkStatusPanel />);
    expect(screen.getByText("1 of 4 tasks completed")).toBeTruthy();   // once: not repeated in the history below
    unmount();
    render(<HomeProjectsPanel onViewAll={vi.fn()} />);
    expect(screen.getByText("1 of 4 tasks completed")).toBeTruthy();
  });

  it("shows it in the history once the project has ended", () => {
    server.data = answer([assignment({ is_current: false, end_date: "2026-12-25" })]);
    render(<WorkStatusPanel />);
    expect(within(screen.getByRole("table")).getByText("0 of 1 tasks completed")).toBeTruthy();
  });

  it("shows the project's status, dates and description", () => {
    server.data = answer([assignment({ project_description: "Portal for the client.", project_start_date: "2026-10-01", project_end_date: "2026-12-31" })]);
    render(<WorkStatusPanel />);
    for (const text of ["Project: Active · 01-10-2026 – 31-12-2026", "Portal for the client."]) expect(screen.getByText(text), text).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("opens and closes a long description, but keeps the Home card short", () => {
    server.data = answer([assignment({ project_description: "Long text. ".repeat(40) })]);
    const { unmount } = render(<WorkStatusPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    fireEvent.click(screen.getByRole("button", { name: "Collapse" }));
    expect(screen.getByRole("button", { name: "Show more" }).getAttribute("aria-expanded")).toBe("false");
    unmount();
    render(<HomeProjectsPanel onViewAll={vi.fn()} />);
    expect(screen.getByText(/^Long text/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("adds nothing when there are no tasks or the server is older", () => {
    server.data = answer([assignment({ tasks: [] }), assignment({ assignment_id: 2, tasks: undefined })]);
    render(<WorkStatusPanel />);
    expect(screen.queryByText(/tasks completed/)).toBeNull();
    expect(screen.getAllByText("Client Portal").length).toBeGreaterThan(0);
  });
});
