"use client";

// The inside of "Edit full record": the section list on the left and the open section on the right.

import BasicPayStep from "../../hire/[hireActionId]/_components/BasicPayStep";
import DocumentsChecklistStep from "../../hire/[hireActionId]/_components/DocumentsChecklistStep";
import StatutoryAccountsStep from "../../hire/[hireActionId]/_components/StatutoryAccountsStep";
import { DocumentReaderBar } from "@/components/documents/RecordDocumentReader";
import { useT } from "@/hooks/useI18n";
import type { useEditRecordDocuments } from "@/hooks/useEditRecordDocuments";
import type { useEditRecordForm } from "@/hooks/useEditRecordForm";
import type { useEditRecordUploads } from "@/hooks/useEditRecordUploads";
import { formatDateTime } from "@/lib/formatDate";
import { fullName, initials, type Employee } from "../_data";
import EditRecordEducationStep from "./EditRecordEducationStep";
import EditRecordPhotoField from "./EditRecordPhotoField";
import EditRecordEmploymentStep from "./EditRecordEmploymentStep";
import { EditRecordAssetsStep, EditRecordFamilyStep } from "./EditRecordListSteps";
import EditRecordPersonalStep from "./EditRecordPersonalStep";
import EditRecordSidebar, { EDIT_STEPS } from "./EditRecordSidebar";
import type { EditRecordForm } from "./editRecordForm";
import { EDIT_STEP } from "./editRecordSave";

type Uploads = ReturnType<typeof useEditRecordUploads>;
type RecordDocuments = ReturnType<typeof useEditRecordDocuments>["recordDocuments"];

interface Props {
  employee: Employee;
  editor: ReturnType<typeof useEditRecordForm>;
  uploads: Uploads;
  recordDocuments: RecordDocuments;
  step: number;
  onStepChange: (step: number) => void;
  offeredDraft: { updated_at: string } | null;
  onResumeDraft: () => void;
  onDiscardDraft: () => void;
  contact: { canEdit: boolean; isLoginChangeConfirmed: boolean; onLoginChangeConfirmed: (isConfirmed: boolean) => void };
  problem: { message: string; fieldErrors: Record<string, string> } | null;
  /** The position or the name was changed in its own form: the record and what shows it are out of date. */
  onChangedElsewhere: () => void;
  /** Somebody typed or chose something: the message about the last save no longer describes what is on screen. */
  onTyped: () => void;
}

const isMissingRequired = ({ personal, statutory }: EditRecordForm): boolean =>
  [personal.firstName, personal.lastName, personal.dateOfBirth, personal.gender, personal.nationality, statutory.account_holder_name].some(value => !value.trim());

export default function EditRecordBody(props: Props) {
  const t = useT();
  const { editor, step, onStepChange, problem } = props;
  if (editor.loadError) {
    return (
      <div className="flex flex-col items-center justify-center py-20 gap-3 text-[13px]" role="alert">
        <div className="alert alert-error"><i className="ti ti-alert-circle" aria-hidden="true" /> {editor.loadError}</div>
        <button type="button" className="btn btn-filled btn-sm" onClick={editor.retry}>{t("Try again")}</button>
      </div>
    );
  }
  if (!editor.form) {
    return (
      <div className="flex items-center justify-center py-20 gap-2 text-[13px]" style={{ color: "var(--on-variant)" }}>
        <i className="ti ti-loader-2 animate-spin text-[22px]" style={{ color: "var(--primary)" }} aria-hidden="true" />{t("Loading…")}
      </div>
    );
  }
  const isEmployment = step === EDIT_STEP.employment;
  return (
    <div className="wiz hire-wiz wiz-sections">
      <EditRecordSidebar currentStep={step} onStepClick={onStepChange} hasMissing={isMissingRequired(editor.form)} />
      <div className="wiz-main">
        <div className="stephead">
          <div>
            {isEmployment ? <h3><em className="hl">{t("Employment")}</em> {t("details")}</h3> : <h3>{t(EDIT_STEPS[step].label)}</h3>}
            <p>{isEmployment ? t("Position, reporting line, work setup and pay.") : t(EDIT_STEPS[step].sub)}</p>
          </div>
          <span className="wiz-required-note"><span className="req">*</span> {t("Required fields")}</span>
        </div>
        <DraftOffer {...props} />
        <div className="wiz-body" onInput={props.onTyped}>
          {problem && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" aria-hidden="true" /><div>{problem.message}</div></div>}
          <div className="mstep on"><OpenStep {...props} form={editor.form} /></div>
        </div>
      </div>
    </div>
  );
}

function DraftOffer({ offeredDraft, onResumeDraft, onDiscardDraft }: Props) {
  const t = useT();
  if (!offeredDraft) return null;
  return (
    <div className="wiz-draft-offer">
      <span>{t("You have unsaved draft changes from {date}.", { date: formatDateTime(offeredDraft.updated_at) })}</span>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onDiscardDraft}>{t("Discard draft and start fresh")}</button>
      <button type="button" className="btn btn-filled btn-sm" onClick={onResumeDraft}>{t("Resume draft")}</button>
    </div>
  );
}

function OpenStep({ employee, editor, uploads, recordDocuments, step, contact, problem, form, onChangedElsewhere }: Props & { form: EditRecordForm }) {
  const { update, record, documents, hiddenSections } = editor;
  const errors = problem?.fieldErrors ?? {};
  const files = { documents, uploading: uploads.uploadingType, onUploadDoc: uploads.uploadDocument };
  if (step === EDIT_STEP.personal) {
    return (
      <>
        <EditRecordPhotoField name={fullName(employee)} initialsText={initials(form.personal.firstName, form.personal.lastName)} uploads={uploads} />
        <div className="divider" />
        <EditRecordPersonalStep form={form} onChange={update} employeeCode={employee.code} errors={errors} savedContact={editor.baseline?.personal ?? form.personal} onNameCorrected={onChangedElsewhere}
          canEditContact={contact.canEdit} isLoginChangeConfirmed={contact.isLoginChangeConfirmed} onLoginChangeConfirmed={contact.onLoginChangeConfirmed} />
      </>
    );
  }
  if (step === EDIT_STEP.employment) {
    return (
      <EditRecordEmploymentStep employeeCode={employee.code} value={form.employment} onChange={employment => update(held => ({ ...held, employment }))}
        onPositionChanged={onChangedElsewhere} noticeDuringProbation={record?.notice?.during_probation_days} companyNotice={record?.notice?.after_confirmation_days}
        positionTitle={record?.designation ?? ""} orgUnitName={record?.org_unit_name || record?.department || ""}
        reportingManagerName={record?.reporting_manager?.name ?? ""} currentDottedLineManager={record?.dotted_line_manager}
        canChangeWeeklyOff={record?.can_change_weekly_off === true} weeklyOffName={record?.weekly_off_policy_name ?? ""} />
    );
  }
  if (step === EDIT_STEP.pay) return <BasicPayStep annualCtc={form.employment.annual_ctc} salaryStructureId={form.employment.salary_structure} branchName={form.employment.branch} />;
  if (step === EDIT_STEP.statutory) {
    const { pan_masked, aadhaar_masked, passport_masked, uan_masked, account_number_masked, ifsc_code_masked } = record?.profile ?? {};
    return (
      <StatutoryAccountsStep value={form.statutory} onChange={statutory => update(held => ({ ...held, statutory }))} errors={errors}
        onFile={{ pan_number: pan_masked ?? "", aadhaar_number: aadhaar_masked ?? "", passport_number: passport_masked ?? "", uan_number: uan_masked ?? "",
          account_number: account_number_masked ?? "", ifsc_code: ifsc_code_masked }}
        locks={recordDocuments.locks} onReveal={recordDocuments.onReveal} topSlot={<DocumentReaderBar documents={recordDocuments} />}
        {...files} docError={uploads.documentError} onDeleteDoc={uploads.refuseDelete} />
    );
  }
  if (step === EDIT_STEP.family) return <EditRecordFamilyStep form={form} onChange={update} isHidden={hiddenSections.includes("family")} />;
  if (step === EDIT_STEP.education) return <EditRecordEducationStep form={form} onChange={update} fieldConfig={editor.fieldConfig} {...files} isListHidden={hiddenSections.includes("education")} />;
  if (step === EDIT_STEP.documents) {
    return <DocumentsChecklistStep documents={documents} uploading={uploads.uploadingType} error={uploads.documentError} onUpload={uploads.uploadDocument} onDelete={uploads.refuseDelete} hasExperienceEntries={form.experienceEntries.length > 0} />;
  }
  return <EditRecordAssetsStep form={form} onChange={update} isHidden={hiddenSections.includes("assets")} />;
}
