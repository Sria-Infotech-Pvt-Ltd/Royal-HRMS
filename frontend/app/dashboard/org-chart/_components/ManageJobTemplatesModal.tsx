"use client";

// The job templates, one per grade. Only their name can be changed: adding, switching off and deleting stay hidden until there is
// more to a template than its grade.

import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { gradeTemplates } from "@/lib/jobGrades";
import type { JobTemplate } from "@/types/orgStructure";

interface Props {
  jobs: JobTemplate[];
  canEdit: boolean;
  onClose: () => void;
  onChanged: () => void;
}

export default function ManageJobTemplatesModal({ jobs, canEdit, onClose, onChanged }: Props) {
  const t = useT();
  const [problem, setProblem] = useState("");
  const [savedId, setSavedId] = useState<string | null>(null);
  const templates = gradeTemplates(jobs);

  async function rename(template: JobTemplate, input: HTMLInputElement) {
    const name = input.value.trim();
    if (!name || name === template.name) { input.value = template.name; return; }
    setProblem("");
    setSavedId(null);
    try {
      await clientApi.patch(API.orgStructure.jobTemplates.detail(template.id), { name });
      setSavedId(template.id);
      onChanged();
    } catch (error) {
      input.value = template.name;   // the box never shows a name that was not saved
      setProblem((error as { message?: string })?.message ?? t("Failed to update job template."));
    }
  }

  return (
    <Modal
      title={<><i className="ti ti-briefcase" style={{ marginRight: 8 }} aria-hidden="true" />{t("Manage job templates")}</>}
      onClose={onClose} maxWidth={560} size="lg" scrollBody
      footer={<button type="button" className="btn btn-ghost" onClick={onClose}>{t("Close")}</button>}
    >
      <p style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 14 }}>
        {t("One job template for each grade. Choosing one for a position fills in its grade. The designation always comes from the position title.")}
      </p>
      {problem && (
        <div role="alert" style={{ marginBottom: 14, padding: "10px 14px", background: "rgba(220,38,38,0.06)", border: "1px solid rgba(220,38,38,0.2)", borderRadius: 8, color: "var(--error)", fontSize: 13 }}>
          {problem}
        </div>
      )}
      <div className="table-wrap">
        <table style={{ display: "table" }}>{/* two columns fit everywhere, so no sideways-scrolling table on small screens */}
          <thead><tr><th style={{ width: 90 }}>{t("Grade")}</th><th>{t("Name")}</th></tr></thead>
          <tbody>
            {templates.map(template => (
              <tr key={template.id}>
                <td style={{ fontWeight: 700 }}>{template.band}</td>
                <td>
                  <input
                    key={template.name} className="field-input" defaultValue={template.name} maxLength={150} disabled={!canEdit}
                    aria-label={t("Name of the job template for grade {grade}", { grade: template.band })}
                    onBlur={event => rename(template, event.target)} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }}
                  />
                  {savedId === template.id && <span role="status" style={{ fontSize: 11.5, color: "var(--success)" }}>{t("Saved")}</span>}
                </td>
              </tr>
            ))}
            {templates.length === 0 && (
              <tr><td colSpan={2} style={{ textAlign: "center", padding: "32px 0", color: "var(--on-variant)" }}>{t("No job templates yet.")}</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </Modal>
  );
}
