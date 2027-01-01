"use client";

// Title, grade, org unit, job template and company code of one position. When somebody holds it, the title, org unit and job template
// are locked; a superuser may correct the title and the job template. The title is what the person is called; the job template only sets
// the grade. The server decides the same.

import SearchableSelect from "@/components/SearchableSelect";
import { confirmDialog } from "@/components/DialogProvider";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import GradeSelect from "@/components/orgStructure/GradeSelect";
import JobTemplateSelect from "@/components/orgStructure/JobTemplateSelect";
import { useT } from "@/hooks/useI18n";
import { templateGrade } from "@/lib/jobGrades";
import type { JobTemplate, OrgUnit, Position } from "@/types/orgStructure";
import type { BranchOption } from "./OrgStructureClient";

interface Props {
  position: Position;
  units: OrgUnit[];
  jobs: JobTemplate[];
  branches: BranchOption[];
  branchList: MasterListState;
  canEdit: boolean;
  isSuperuser: boolean;
  /** True when it was saved. */
  onField: (field: string, value: string | null) => Promise<boolean>;
}

export default function PositionDetailFields({ position, units, jobs, branches, branchList, canEdit, isSuperuser, onField }: Props) {
  const t = useT();
  const personName = position.holder_name ?? position.scheduled?.employee_name ?? "";
  // A seat kept for somebody whose account is disabled changes like a filled one, but their name is not shown here.
  const isFilled = Boolean(position.holder || position.scheduled || position.is_seat_kept);
  const canCorrect = canEdit && (!isFilled || isSuperuser);

  /** Says what the person in this position will be called before it is saved; a vacant one is saved at once. */
  async function isAgreed(designation: string): Promise<boolean> {
    if (!isFilled) return true;
    const body = position.is_seat_kept
      ? t("This position is kept for an employee whose account is disabled. Their designation will be “{designation}”. The change is recorded.", { designation })
      : t("This position belongs to {name}, so their designation will be “{designation}”. The change is recorded.", { name: personName, designation });
    return confirmDialog({ body, confirmLabel: t("Change") });
  }

  async function saveTitle(input: HTMLInputElement) {
    const title = input.value.trim();
    const isWanted = title !== "" && title !== position.title;
    const isSaved = isWanted && await isAgreed(title) && await onField("title", title);
    if (!isSaved) input.value = position.title;   // the box never shows a title that was not saved
  }

  return (
    <>
      {canEdit && isFilled && !position.is_seat_kept && (
        <div style={{ marginBottom: 12, fontSize: 12, color: "var(--on-variant)" }}>
          <i className={isSuperuser ? "ti ti-info-circle" : "ti ti-lock"} style={{ marginRight: 6 }} aria-hidden="true" />
          {isSuperuser
            ? t("This position is filled. As a superuser you can change its title and job template. The org unit stays locked: to move the person, use Change position on their record.")
            : <>{t("This position is filled: its title, org unit and job template are locked, and it cannot be deactivated.")}{" "}
              {t("A new position or department goes through Change position on the employee's record, with HR approval.")}</>}
        </div>
      )}
      <div className="form-row cols-2">
        <div className="field-group">
          <label className="field-label" htmlFor="position-title">{t("Position title")}</label>
          <input id="position-title" key={position.title} className="field-input" defaultValue={position.title} maxLength={150} disabled={!canCorrect} onBlur={event => saveTitle(event.target)} />
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="position-grade">{t("Grade")}</label>
          <GradeSelect
            id="position-grade" value={position.grade} disabled={!canEdit} onChange={value => onField("grade", value)}
            isFromTemplate={templateGrade(jobs, position.job_template) !== null}
          />
        </div>
        <div className="field-group">
          <label className="field-label">{t("Org unit")}</label>
          <SearchableSelect
            value={position.org_unit} disabled={!canEdit || isFilled} onChange={value => onField("org_unit", value)}
            options={units.map(unit => ({ value: unit.id, label: unit.name }))} inputClassName="field-input"
          />
        </div>
        <div className="field-group">
          <label className="field-label">{t("Job template")}</label>
          <JobTemplateSelect
            jobs={jobs} value={position.job_template ?? ""} currentName={position.job_template_name} disabled={!canCorrect}
            onChange={id => { if (id !== (position.job_template ?? "")) onField("job_template", id || null); }}
          />
        </div>
        <div className="field-group">
          <label className="field-label">{t("Company Code")} <span style={{ fontWeight: 400, color: "var(--on-variant)" }}>{t("(optional — leave unset for a company-wide seat)")}</span></label>
          <SearchableSelect
            value={position.branch != null ? String(position.branch) : ""} disabled={!canEdit} onChange={value => onField("branch", value || null)}
            placeholder={t("Company-wide")} options={branches.map(branch => ({ value: String(branch.id), label: branch.branch_name }))}
            inputClassName="field-input" master={canEdit ? { kind: "branch", list: branchList } : undefined}
          />
        </div>
      </div>
    </>
  );
}
