"use client";

// The grade of a position: one of the structure, or the one it had before the structure until a new one is chosen.

import { useT } from "@/hooks/useI18n";
import { GRADE_LEVELS, isGrade } from "@/lib/jobGrades";

interface Props {
  id: string;
  value: string;
  onChange: (grade: string) => void;
  /** The job template decides the grade, so it cannot be chosen here. */
  isFromTemplate: boolean;
  disabled?: boolean;
  className?: string;
}

export default function GradeSelect({ id, value, onChange, isFromTemplate, disabled = false, className = "field-input field-select" }: Props) {
  const t = useT();
  return (
    <>
      <select
        id={id} className={className} value={value} disabled={disabled || isFromTemplate} onChange={event => onChange(event.target.value)}
        aria-describedby={isFromTemplate ? `${id}-note` : undefined} suppressHydrationWarning
      >
        <option value="">{t("Not set")}</option>
        {value !== "" && !isGrade(value) && <option value={value}>{t("{grade} (earlier grade)", { grade: value })}</option>}
        {GRADE_LEVELS.map(({ level, grades }) => (
          <optgroup key={level} label={t("Level {level}", { level })}>
            {grades.map(grade => <option key={grade} value={grade}>{grade}</option>)}
          </optgroup>
        ))}
      </select>
      {isFromTemplate && (
        <p id={`${id}-note`} style={{ fontSize: 11.5, color: "var(--on-variant)", margin: "4px 0 0" }}>{t("Filled in by the job template.")}</p>
      )}
    </>
  );
}
