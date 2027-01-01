"use client";

// The job template of a position: one per grade. A template from before the grade structure is shown while the position still has it.

import SearchableSelect from "@/components/SearchableSelect";
import { useT } from "@/hooks/useI18n";
import { gradeTemplates, templateLabel } from "@/lib/jobGrades";
import type { JobTemplate } from "@/types/orgStructure";

interface Props {
  jobs: JobTemplate[];
  value: string;
  onChange: (id: string) => void;
  /** The name of the template the position has, in case it is no longer offered. */
  currentName?: string | null;
  disabled?: boolean;
  inputClassName?: string;
}

export default function JobTemplateSelect({ jobs, value, onChange, currentName, disabled, inputClassName = "field-input" }: Props) {
  const t = useT();
  const offered = gradeTemplates(jobs).map(job => ({ value: job.id, label: templateLabel(job) }));
  const isRetired = value !== "" && !offered.some(option => option.value === value);
  return (
    <SearchableSelect
      value={value} onChange={onChange} disabled={disabled} placeholder={t("None")} inputClassName={inputClassName}
      options={[
        ...(value ? [{ value: "", label: t("None") }] : []),
        ...(isRetired ? [{ value, label: t("{name} (no longer offered)", { name: currentName ?? "" }) }] : []),
        ...offered,
      ]}
    />
  );
}
