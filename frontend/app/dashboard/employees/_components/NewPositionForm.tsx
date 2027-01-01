"use client";

// Hire employee > "Create a new position": a vacant position in the chosen org unit, without leaving the dialog.

import { useState } from "react";
import GradeSelect from "@/components/orgStructure/GradeSelect";
import JobTemplateSelect from "@/components/orgStructure/JobTemplateSelect";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { templateGrade } from "@/lib/jobGrades";
import type { JobTemplate, Position, PositionPayload } from "@/types/orgStructure";

interface Props {
  orgUnitId: string;
  unitName: string;
  onCreated: (position: Position) => void;
  onCancel: () => void;
}

export default function NewPositionForm({ orgUnitId, unitName, onCreated, onCancel }: Props) {
  const t = useT();
  const { data } = useFetch<JobTemplate[]>(API.orgStructure.jobTemplates.list);
  const jobs = data ?? [];
  const [title, setTitle] = useState("");
  const [jobTemplate, setJobTemplate] = useState("");
  const [grade, setGrade] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [problem, setProblem] = useState("");

  function chooseTemplate(id: string) {
    setJobTemplate(id);
    setGrade(templateGrade(jobs, id) ?? grade);
  }

  async function create() {
    if (!title.trim()) { setProblem(t("Position title is required.")); return; }
    setIsCreating(true);
    setProblem("");
    const payload: PositionPayload = { org_unit: orgUnitId, title: title.trim(), job_template: jobTemplate || null, grade, is_chief: false };
    try {
      const response = await clientApi.post<{ data: Position }>(API.orgStructure.positions.list, payload);
      onCreated(response.data.data);
    } catch (error) {
      setProblem((error as { message?: string })?.message || t("Could not create the position. Please try again."));
      setIsCreating(false);
    }
  }

  return (
    <div className="rounded-lg p-3.5 space-y-3" style={{ background: "var(--sunken)" }}>
      <div className="section-label" style={{ margin: 0 }}>{t("New position in {unit}", { unit: unitName })}</div>
      {problem && (
        <div className="flex items-start gap-2 px-3.5 py-2.5 rounded-lg" style={{ background: "var(--crit-bg)", color: "var(--crit)" }} role="alert">
          <i className="ti ti-alert-circle text-[14px] mt-0.5 flex-shrink-0" aria-hidden="true" />
          <span className="text-[13px]">{problem}</span>
        </div>
      )}
      <div className="f">
        <label htmlFor="new-position-title">{t("Position title")} <span className="req">*</span></label>
        <input id="new-position-title" type="text" value={title} maxLength={150} onChange={event => setTitle(event.target.value)} placeholder={t("e.g. Senior Executive")} className="finput" />
      </div>
      <div className="g2">
        <div className="f">
          <label>{t("Job Template")}</label>
          <JobTemplateSelect jobs={jobs} value={jobTemplate} onChange={chooseTemplate} inputClassName="finput" />
        </div>
        <div className="f">
          <label htmlFor="new-position-grade">{t("Grade")}</label>
          <GradeSelect id="new-position-grade" className="finput" value={grade} onChange={setGrade} isFromTemplate={templateGrade(jobs, jobTemplate) !== null} />
        </div>
      </div>
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onCancel} disabled={isCreating} className="btn btn-ghost">{t("Cancel")}</button>
        <button type="button" onClick={create} disabled={isCreating} className="btn btn-filled">{isCreating ? t("Creating…") : t("Create position")}</button>
      </div>
    </div>
  );
}
