"use client";

// Every task Project Budgeting sent for one person, across all their projects: open, overdue and completed, with a search.
// Shows nothing when the viewer may not see this person's Work Status (403/404).

import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import { TASKS_PER_PAGE, useWorkTaskList } from "@/hooks/useWorkTasks";
import type { WorkTaskPage, WorkTaskView } from "@/types/workStatus";
import WorkTaskItem from "./WorkTaskItem";
import "./workTasks.css";

const VIEWS: { key: WorkTaskView; label: string }[] = [
  { key: "open", label: "Open tasks" }, { key: "overdue", label: "Overdue" }, { key: "completed", label: "Completed" }, { key: "all", label: "All" },
];
const EMPTY_TEXT: Record<WorkTaskView, string> = {
  open: "No open tasks.", overdue: "Nothing is overdue.", completed: "No completed tasks yet.", all: "No tasks have arrived from Project Budgeting yet.",
};

interface Props {
  /** Omit for the signed-in employee's own tasks. */
  employeeId?: string;
}

export default function WorkTasksCard({ employeeId }: Props) {
  const t = useT();
  const list = useWorkTaskList(employeeId);
  const { data, loading, error, status, view } = list;
  if (status === 403 || status === 404) return null;
  const hasTasks = !data || data.counts.all > 0;

  return (
    <section className="card mb-16 wt-card" aria-label={t("Tasks")}>
      <div className="card-header wt-head">
        <div className="card-title"><i className="ti ti-checklist" /> {t("Tasks")}</div>
        <span className="badge badge-neutral" title={t("Edit assignments in Project Budgeting; they sync here automatically.")}>
          <i className="ti ti-lock" /> {t("Managed in Project Budgeting")}
        </span>
      </div>
      {hasTasks && (
        <div className="wt-tools">
          <div className="wt-views" role="group" aria-label={t("Status")}>
            {VIEWS.map(({ key, label }) => (
              <button key={key} type="button" aria-pressed={view === key} className={key === "overdue" && data?.counts.overdue ? "has-late" : undefined} onClick={() => list.openView(key)}>
                {t(label)} {data && <span className="wt-count">{data.counts[key]}</span>}
              </button>
            ))}
          </div>
          <label className="wt-search">
            <i className="ti ti-search" aria-hidden="true" />
            <input type="search" value={list.searchText} onChange={event => list.searchFor(event.target.value)} placeholder={t("Search tasks")} aria-label={t("Search tasks")} />
          </label>
        </div>
      )}
      {error && !data ? (
        <div className="wt-empty" role="alert">
          <p>{t("Could not load the tasks.")}</p>
          <button type="button" className="btn btn-outline btn-sm" onClick={list.refetch}>{t("Try again")}</button>
        </div>
      ) : !data ? (
        <div className="wt-empty" role="status"><i className="ti ti-loader-2 spin" aria-hidden="true" /> {t("Loading…")}</div>
      ) : (
        <TaskRows data={data} isLoading={loading} emptyText={t(!hasTasks ? EMPTY_TEXT.all : list.search ? "No tasks match your search." : EMPTY_TEXT[view])} onPageChange={list.setPage} />
      )}
    </section>
  );
}

function TaskRows({ data, isLoading, emptyText, onPageChange }: { data: WorkTaskPage; isLoading: boolean; emptyText: string; onPageChange: (page: number) => void }) {
  const t = useT();
  if (data.results.length === 0) return <div className="wt-empty" role="status"><i className="ti ti-checklist" aria-hidden="true" /><p>{emptyText}</p></div>;
  return (
    <div aria-busy={isLoading} className={isLoading ? "wt-loading" : undefined}>
      <div className="wt-columns" aria-hidden="true"><span>{t("Task")}</span><span>{t("Due date")}</span><span>{t("Progress")}</span><span>{t("Status")}</span></div>
      <ul className="wt-list" aria-label={t("Tasks")}>
        {data.results.map(task => <WorkTaskItem key={`${task.assignment_id}:${task.task_id}`} task={task} />)}
      </ul>
      {data.total_pages > 1 && <Pagination page={data.page} totalPages={data.total_pages} totalCount={data.count} pageSize={TASKS_PER_PAGE} itemLabel="Tasks" onPageChange={onPageChange} />}
    </div>
  );
}
