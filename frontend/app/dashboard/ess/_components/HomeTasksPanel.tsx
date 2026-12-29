"use client";

// The employee's next open tasks from Project Budgeting on the Home tab. Only shown when there are any: the Work status card
// below it already says when nothing is assigned or when the information could not be loaded.

import "@/components/work-status/workTasks.css";
import WorkTaskItem from "@/components/work-status/WorkTaskItem";
import { useT } from "@/hooks/useI18n";
import { useWorkTasks } from "@/hooks/useWorkTasks";

const TASKS_SHOWN = 5;

interface Props {
  onViewAll: () => void;
}

export default function HomeTasksPanel({ onViewAll }: Props) {
  const t = useT();
  const { data } = useWorkTasks(undefined, { view: "open", pageSize: TASKS_SHOWN });
  if (!data || data.results.length === 0) return null;
  const { open, overdue } = data.counts;
  return (
    <section className="card wt-card" style={{ marginBottom: 20 }} aria-label={t("My tasks")}>
      <div className="card-header wt-head">
        <div className="card-title" style={{ fontSize: 20 }}>
          <i className="ti ti-checklist" /> {t("My tasks")} <span className="wt-count">{open}</span>
          {overdue > 0 && <span className="badge badge-error">{t("Overdue")}: {overdue}</span>}
        </div>
        <button type="button" onClick={onViewAll} className="btn btn-ghost btn-sm">{t("View all")} <i className="ti ti-arrow-right" /></button>
      </div>
      <ul className="wt-list" aria-label={t("My tasks")}>
        {data.results.map(task => <WorkTaskItem key={`${task.assignment_id}:${task.task_id}`} task={task} isSummary />)}
      </ul>
      {open > data.results.length && <button type="button" className="wt-more" onClick={onViewAll}>{t("+{count} more", { count: open - data.results.length })}</button>}
    </section>
  );
}
