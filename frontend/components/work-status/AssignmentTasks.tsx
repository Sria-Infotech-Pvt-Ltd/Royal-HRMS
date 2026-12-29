"use client";

// How far the tasks of one assignment are. The tasks themselves are in the Tasks list (WorkTasksCard). Nothing without tasks.

import { useT } from "@/hooks/useI18n";
import type { WorkStatusTask } from "@/types/workStatus";
import "./workTasks.css";

export default function AssignmentTasks({ tasks }: { tasks: WorkStatusTask[] }) {
  const t = useT();
  if (tasks.length === 0) return null;
  const doneCount = tasks.filter(task => task.task_status === "completed").length;
  return (
    <div className="wt-progress" style={{ marginTop: 8, maxWidth: 320 }}>
      <div className="wt-bar" aria-hidden="true"><span style={{ width: `${(doneCount / tasks.length) * 100}%` }} /></div>
      <span>{t("{done} of {total} tasks completed", { done: doneCount, total: tasks.length })}</span>
    </div>
  );
}
