"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import ApprovalAssignmentFields from "@/components/approvals/ApprovalAssignmentFields";
import { personLine } from "@/components/approvals/approverLabels";
import ChangePositionButton from "@/components/positionChange/ChangePositionButton";
import { useToast } from "@/components/ToastProvider";
import { useApproverAssignments } from "@/hooks/useApproverAssignments";
import { usePositionChangeState } from "@/hooks/usePositionChangeState";
import { EMPTY_APPROVER_SELECTION, type ApprovalStage, type ApproverAssignments, type ApproverSelection } from "@/types/approvers";
import { Row, SectionCard } from "./EmployeeDrawerParts";

interface Props {
  employeeCode: string;
  position: string;
  department: string;
  /** After the assignments were saved, or a position change was requested: refresh the audit trail and the list behind. */
  onSaved?: () => void;
}

function selectionOf(assignments: ApproverAssignments): ApproverSelection {
  return {
    dotted_line_manager_id: assignments.dotted_line_manager.assigned?.id ?? "",
    hr_id: assignments.hr_approver.assigned?.id ?? "",
  };
}

/** HR's "Position & reporting" on an employee record: who the employee reports to and who approves their requests. The position and the
 * department stand in "Employment & Assignment" on the same page, so here the position shows only while editing, where it can be changed.
 * The reporting manager and the approvers follow the organisation chart. The dotted-line manager and the HR partner are changed here, with
 * an audit entry; the position goes through a position change request, or is changed directly by whoever an administrator allowed to. */
export default function ApprovalAssignmentsSection({ employeeCode, position, department, onSaved }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const { assignments, loading, error, saving, fieldErrors, saveError, save } = useApproverAssignments(employeeCode);
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState<ApproverSelection>(EMPTY_APPROVER_SELECTION);
  const title = t("Position & reporting");

  if (loading && !assignments) return <SectionCard icon="ti-sitemap" title={title}><Row label={t("Status")} value={t("Loading…")} /></SectionCard>;
  if (error || !assignments) return null;   // no permission to see approvers, or the record is outside this user's scope

  const startEditing = () => { setDraft(selectionOf(assignments)); setIsEditing(true); };
  const submit = async () => {
    if (!(await save(draft))) return;
    setIsEditing(false);
    showToast(t("Employee details updated successfully."), "success");
    onSaved?.();
  };

  return (
    <SectionCard icon="ti-sitemap" title={title} list={!isEditing}>
      {isEditing ? (
        <>
          <PositionLine employeeCode={employeeCode} position={position} department={department} onSaved={() => onSaved?.()} />
          <ApprovalAssignmentFields
            value={draft} onChange={setDraft} employeeId={employeeCode} errors={fieldErrors} automatic={assignments.automatic}
            assigned={{ dotted_line_manager_id: assignments.dotted_line_manager.assigned, hr_id: assignments.hr_approver.assigned }}
          />
          {saveError && Object.keys(fieldErrors).length === 0 && <div className="alert alert-error" role="alert" style={{ marginTop: 12 }}>{saveError}</div>}
          <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
            <button type="button" className="btn btn-filled" onClick={submit} disabled={saving}>{saving ? t("Saving…") : t("Save")}</button>
            <button type="button" className="btn btn-ghost" onClick={() => setIsEditing(false)} disabled={saving}>{t("Cancel")}</button>
          </div>
        </>
      ) : (
        <>
          <Row label={t("Reporting manager")} value={assignments.automatic.reporting_manager.user ? personLine(assignments.automatic.reporting_manager.user) : t("Not assigned")} />
          {assignments.automatic.reporting_manager.message && <Note text={assignments.automatic.reporting_manager.message} />}
          <Row label={t("Dotted-line manager")} value={assignments.dotted_line_manager.assigned ? personLine(assignments.dotted_line_manager.assigned) : t("None")} />
          {assignments.chain.stages.map(stage => <StageRow key={stage.stage} stage={stage} />)}
          {assignments.chain.warnings.map(warning => <p key={warning} style={{ margin: "6px 0 0", fontSize: 12, color: "var(--warn, #b45309)" }}>{warning}</p>)}
          {assignments.can_edit && <button type="button" className="btn btn-ghost" style={{ marginTop: 8 }} onClick={startEditing}><i className="ti ti-edit" aria-hidden="true" /> {t("Edit")}</button>}
        </>
      )}
    </SectionCard>
  );
}

function StageRow({ stage }: { stage: ApprovalStage }) {
  const t = useT();
  const person = stage.user ? personLine(stage.user) : t("Not assigned");
  return (
    <>
      <Row label={t(stage.label)} value={stage.status === "skipped" ? t("Not needed (manager)") : person} />
      {stage.status !== "skipped" && stage.note && <Note text={stage.note} />}
    </>
  );
}

function Note({ text }: { text: string }) {
  return <p style={{ margin: "2px 0 0", fontSize: 11.5, color: "var(--muted)" }}>{text}</p>;
}

/** The position while editing: held now, and the way to change it for whoever may ask for that. */
function PositionLine({ employeeCode, position, department, onSaved }: Required<Props>) {
  const t = useT();
  const change = usePositionChangeState(employeeCode);
  return (
    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, marginBottom: 14, paddingBottom: 12, borderBottom: "1px solid var(--line-soft)" }}>
      <div style={{ flex: "1 1 220px", minWidth: 0 }}>
        <div style={{ fontSize: 12, color: "var(--muted)" }}>{t("Position")}</div>
        <b>{[position || t("Not assigned"), department].filter(Boolean).join(" · ")}</b>
        <div className="hint">{change.data?.is_direct
          ? t("You may change the position directly. No approval is needed, and the change is recorded.")
          : t("A new position is requested by the reporting manager and takes effect when HR approves it.")}</div>
      </div>
      {change.data?.can_raise && <ChangePositionButton employeeCode={employeeCode} state={change.data} onSaved={() => { change.refetchQuietly(); onSaved(); }} />}
    </div>
  );
}
