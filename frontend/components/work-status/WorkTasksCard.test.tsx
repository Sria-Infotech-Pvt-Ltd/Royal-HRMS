// @vitest-environment jsdom
// The task list from Project Budgeting: the full card (views, search, pages) and the short one on Home.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatDate } from "@/lib/formatDate";
import type { WorkTask, WorkTaskPage } from "@/types/workStatus";

const server = vi.hoisted(() => ({ page: null as unknown, status: null as number | null, error: null as string | null, urls: [] as string[], refetch: vi.fn() }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string) => { server.urls.push(url); return { data: server.page, loading: false, error: server.error, status: server.status, refetch: server.refetch }; },
}));

import HomeTasksPanel from "@/app/dashboard/ess/_components/HomeTasksPanel";
import WorkTasksCard from "./WorkTasksCard";

const task = (over: Partial<WorkTask> = {}): WorkTask => ({
  assignment_id: 2, task_id: "8", task_name: "Create", task_description: "create a task and testing", task_status: "in_progress", task_status_display: "In Progress",
  progress_percent: 40, due_date: "2099-01-15", is_overdue: false, project_name: "Client Portal", project_code: "PRJ-002", milestone_name: "Testing",
  assignment_end_date: null, is_assignment_current: true, ...over,
});
const answer = (results: WorkTask[], over: Partial<WorkTaskPage> = {}): WorkTaskPage => ({
  count: results.length, page: 1, page_size: 20, total_pages: 1, results, counts: { open: results.length, overdue: 0, completed: 0, all: results.length }, ...over,
});
const lastUrl = () => new URL(server.urls[server.urls.length - 1], "http://x");

beforeEach(() => { Object.assign(server, { page: answer([task()]), status: null, error: null, urls: [] }); server.refetch.mockClear(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("the task list", () => {
  it("shows the task with its description, project, due date, progress and status", () => {
    render(<WorkTasksCard />);
    const row = within(screen.getByRole("listitem"));
    for (const text of ["#8", "create a task and testing", "Client Portal · Testing", "40%", "In Progress"]) expect(row.getByText(text), text).toBeTruthy();
    expect(screen.getByRole("listitem").textContent).toContain("Create");
    expect(screen.getByRole("listitem").textContent).toContain("15-01-2099");
    expect(row.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("40");
    expect(lastUrl().pathname).toBe("/work-status/me/tasks/");
    expect(lastUrl().searchParams.get("view")).toBe("open");
  });

  it("says when a task is late, due today, or belongs to an assignment that has ended", () => {
    server.page = answer([
      task({ task_id: "1", due_date: "2026-01-01", is_overdue: true }), task({ task_id: "2", due_date: isoToday() }),
      task({ task_id: "3", is_assignment_current: false, assignment_end_date: "2026-12-25", milestone_name: "" }),
      task({ task_id: "4", due_date: isoToday(), task_status: "completed", task_status_display: "Completed" }),
    ]);
    render(<WorkTasksCard />);
    const [late, today, ended, done] = screen.getAllByRole("listitem");
    expect(within(late).getByText("Overdue")).toBeTruthy();
    expect(within(today).getByText("Due today")).toBeTruthy();
    expect(within(ended).getByText("Client Portal · Whole project")).toBeTruthy();
    expect(within(ended).getByText("Assignment ended 25-12-2026")).toBeTruthy();
    expect(within(done).queryByText("Due today")).toBeNull();
  });

  it("shows only what was sent", () => {
    server.page = answer([task({ task_description: "", task_status: "", task_status_display: "", progress_percent: null, due_date: null })]);
    render(<WorkTasksCard />);
    expect(screen.getByText("No due date")).toBeTruthy();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(document.querySelector(".badge-info")).toBeNull();
  });

  it("never treats a task's text as HTML", () => {
    server.page = answer([task({ task_name: "<img src=x onerror=alert(1)>", task_description: "<b>bold</b>" })]);
    render(<WorkTasksCard />);
    expect(document.querySelector("img, b")).toBeNull();
    expect(screen.getByText("<b>bold</b>")).toBeTruthy();
  });

  it("switches views, searches after a pause, and starts again on page 1", () => {
    vi.useFakeTimers();
    server.page = answer([task()], { count: 45, total_pages: 3, counts: { open: 45, overdue: 2, completed: 7, all: 52 } });
    render(<WorkTasksCard employeeId="9000027" />);
    expect(lastUrl().pathname).toBe("/work-status/9000027/tasks/");
    fireEvent.click(screen.getByRole("button", { name: "2" }));
    expect(lastUrl().searchParams.get("page")).toBe("2");
    fireEvent.click(screen.getByRole("button", { name: "Overdue 2" }));
    expect([lastUrl().searchParams.get("view"), lastUrl().searchParams.get("page")]).toEqual(["overdue", "1"]);
    expect(screen.getByRole("button", { name: "Overdue 2" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "  login & more " } });
    expect(lastUrl().searchParams.get("search")).toBeNull();
    act(() => { vi.advanceTimersByTime(300); });
    expect(lastUrl().searchParams.get("search")).toBe("login & more");
  });

  it("tells an empty view, an empty search and no tasks at all apart", () => {
    const nothing = (all: number) => answer([], { counts: { open: 0, overdue: 0, completed: all, all } });
    server.page = nothing(3);
    const { unmount } = render(<WorkTasksCard />);
    expect(screen.getByText("No open tasks.")).toBeTruthy();
    unmount();
    server.page = nothing(0);
    render(<WorkTasksCard />);
    expect(screen.getByText("No tasks have arrived from Project Budgeting yet.")).toBeTruthy();
    expect(screen.queryByRole("searchbox")).toBeNull();
  });

  it("offers another try after an error and disappears for somebody who may not see it", () => {
    Object.assign(server, { page: null, error: "Request failed.", status: 500 });
    const { unmount } = render(<WorkTasksCard />);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(server.refetch).toHaveBeenCalledTimes(1);
    unmount();
    server.status = 404;
    expect(render(<WorkTasksCard employeeId="x" />).container.textContent).toBe("");
  });
});

describe("My tasks on Home", () => {
  it("shows the first open tasks, how many are late, and how many more there are", () => {
    server.page = answer([task({ task_id: "1" }), task({ task_id: "2" })], { counts: { open: 7, overdue: 1, completed: 0, all: 7 } });
    const onViewAll = vi.fn();
    render(<HomeTasksPanel onViewAll={onViewAll} />);
    expect(lastUrl().searchParams.get("page_size")).toBe("5");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Overdue: 1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "+5 more" }));
    expect(onViewAll).toHaveBeenCalledTimes(1);
  });

  it("takes no room when nothing is open", () => {
    server.page = answer([]);
    expect(render(<HomeTasksPanel onViewAll={vi.fn()} />).container.textContent).toBe("");
  });
});

function isoToday(): string {
  return formatDate(new Date()).split("-").reverse().join("-");
}
