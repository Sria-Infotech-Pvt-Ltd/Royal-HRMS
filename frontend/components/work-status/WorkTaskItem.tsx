"use client";

// One task from Project Budgeting: what it is and which project it belongs to, then when it is due, how far it is, and its status.
// Read-only here. The columns become one block when the list is narrow (workTasks.css).

import { useT } from "@/hooks/useI18n";
import type { WorkTask } from "@/types/workStatus";
import WorkDescription from "./WorkDescription";
import { TASK_BADGE, TASK_ICON, fmtDate, isDueToday, taskStatusLabel } from "./workStatusFormat";

interface Props {
  task: WorkTask;
  /** In a summary card: the description is short and cannot be opened. */
  isSummary?: boolean;
}

export default function WorkTaskItem({ task, isSummary = false }: Props) {
  const t = useT();
  const status = taskStatusLabel(task);
  const isDone = task.task_status === "completed";
  const hasEnded = !task.is_assignment_current && task.assignment_end_date;
  const urgency = task.is_overdue ? t("Overdue") : !isDone && isDueToday(task.due_date) ? t("Due today") : null;
  return (
    <li className={`wt-item${isDone ? " is-done" : ""}${task.is_overdue ? " is-late" : ""}`}>
      <i className={`wt-icon ti ${TASK_ICON[task.task_status] ?? "ti-circle"}`} data-status={task.task_status} aria-hidden="true" />
      <div className="wt-main">
        <div className="wt-name">{task.task_name} <span className="wt-id">#{task.task_id}</span></div>
        <WorkDescription text={task.task_description} isSummary={isSummary} />
        <div className="wt-project">
          <i className="ti ti-briefcase" aria-hidden="true" />
          <span>{task.project_name} · {task.milestone_name || t("Whole project")}</span>
          {hasEnded && <span className="wt-ended">{t("Assignment ended {date}", { date: fmtDate(task.assignment_end_date) })}</span>}
        </div>
      </div>
      <div className="wt-due">
        {task.due_date ? <><span className="wt-label">{t("Due")} </span>{fmtDate(task.due_date)}</> : <span className="wt-none">{t("No due date")}</span>}
        {urgency && <div className="wt-urgency">{urgency}</div>}
      </div>
      <div className="wt-progress">
        {task.progress_percent === null ? <span className="wt-none wt-wide">—</span> : (
          <>
            <div className="wt-bar" role="progressbar" aria-label={t("Progress")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={task.progress_percent}>
              <span style={{ width: `${task.progress_percent}%` }} />
            </div>
            <span>{task.progress_percent}%</span>
          </>
        )}
      </div>
      <div className="wt-status">
        {status ? <span className={TASK_BADGE[task.task_status] ?? "badge badge-neutral"}>{status}</span> : <span className="wt-none wt-wide">—</span>}
      </div>
    </li>
  );
}
