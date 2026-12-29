"use client";

// What Project Budgeting says about the project of one assignment (status, dates, description) and how far its tasks are.

import { useT } from "@/hooks/useI18n";
import type { WorkStatusAssignment } from "@/types/workStatus";
import AssignmentTasks from "./AssignmentTasks";
import WorkDescription from "./WorkDescription";
import { fmtDate } from "./workStatusFormat";

export default function AssignmentDetails({ assignment }: { assignment: WorkStatusAssignment }) {
  const t = useT();
  const { project_start_date: start, project_end_date: end } = assignment;
  const project = [
    assignment.project_status_display || assignment.project_status,
    (start || end) && `${fmtDate(start ?? null)} – ${fmtDate(end ?? null)}`,
  ].filter(Boolean).join(" · ");
  return (
    <>
      {project && <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>{t("Project")}: {project}</div>}
      <WorkDescription text={assignment.project_description} />
      <AssignmentTasks tasks={assignment.tasks ?? []} />
    </>
  );
}
