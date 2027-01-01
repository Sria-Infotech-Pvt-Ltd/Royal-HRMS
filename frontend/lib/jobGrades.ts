// The grade structure (the server checks the same list: backend apps/accounts/services_job_grades.py) and its job templates.
// A job template stands for one grade. What a person is called comes from the title of their position, never from the template.

import type { JobTemplate } from "@/types/orgStructure";

export const GRADE_LEVELS = [
  { level: "A", grades: ["A1", "A2", "A3"] },
  { level: "B", grades: ["B1", "B2"] },
  { level: "C", grades: ["C1", "C2"] },
  { level: "D", grades: ["D1"] },
];

export const GRADES = GRADE_LEVELS.flatMap(({ grades }) => grades);

export function isGrade(value: string): boolean {
  return GRADES.includes(value);
}

/** The job templates to choose from, in the order of the grades. Earlier ones are switched off or have another grade. */
export function gradeTemplates(jobs: JobTemplate[]): JobTemplate[] {
  return GRADES.flatMap(grade => jobs.filter(job => job.is_active && job.band === grade));
}

/** The grade a job template fills in, or null when there is none to fill in. */
export function templateGrade(jobs: JobTemplate[], id: string | null): string | null {
  return gradeTemplates(jobs).find(job => job.id === id)?.band ?? null;
}

export function templateLabel({ name, band }: JobTemplate): string {
  return name.includes(band) ? name : `${name} · ${band}`;
}
