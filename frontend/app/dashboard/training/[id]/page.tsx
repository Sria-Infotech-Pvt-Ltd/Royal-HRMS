"use client";

import { use, useState } from "react";
import { useRouter } from "next/navigation";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import {
  apiError, type AssignmentRow, type Course,
} from "@/lib/training";
import { ProgressTable } from "../_components/TrainingTables";
import CourseDetailsForm from "../_components/CourseDetailsForm";
import MaterialsEditor from "../_components/MaterialsEditor";
import AssignPanel from "../_components/AssignPanel";
import Modal from "@/components/Modal";

type Tab = "details" | "materials" | "assign" | "progress";

export default function CourseEditorPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const canEdit = usePermission("training.edit");
  const canDelete = usePermission("training.delete");
  const canAssign = usePermission("training.assign");
  const canReset = usePermission("training.manage_assessments");
  const [tab, setTab] = useState<Tab>("details");
  // Extend one employee's due date (lifts a clock-in block until the new date).
  const [extending, setExtending] = useState<{ row: AssignmentRow; due: string; reason: string; saving: boolean } | null>(null);
  const { showToast } = useToast();
  const { confirm, dialog } = useConfirmDialog();

  const { data: course, loading, error, refetch } = useFetch<Course>(API.training.course(id));
  const { data: progress, refetch: refetchProgress } = useFetch<AssignmentRow[]>(
    tab === "progress" ? API.training.progress(id) : null);

  function remove() {
    if (!course) return;
    confirm({
      title: "Delete Course", confirmLabel: "Delete Course", danger: true,
      message: <>
        <p style={{ margin: "0 0 8px" }}>Delete <b>{course.title}</b>?</p>
        <p style={{ margin: 0, fontSize: 13, color: "var(--on-variant)" }}>
          If employees already have training history for this course, it is archived instead of deleted — their
          progress, assessment results and history are kept. Otherwise this cannot be undone.
        </p>
      </>,
      action: async () => {
        try {
          const res = await clientApi.delete<{ message: string }>(API.training.course(id));
          showToast(res.data.message, "success");
          router.push("/dashboard/training");
        } catch (e) {
          showToast(apiError(e, "Failed to delete the course."), "error");
        }
      },
    });
  }

  function rowAction(r: AssignmentRow, action: "reset" | "remove") {
    const reset = action === "reset";
    confirm({
      title: reset ? "Reset Assessment Attempts" : "Remove Assignment",
      confirmLabel: reset ? "Reset Attempts" : "Remove Assignment", danger: !reset,
      message: reset
        ? <>Give <b>{r.employee.name}</b> a fresh set of assessment attempts for <b>{r.course_title}</b>? Earlier
            attempts stay in the history.</>
        : <>Remove <b>{r.course_title}</b> from <b>{r.employee.name}</b>? This is possible only before they have
            started the training.</>,
      action: async () => {
        try {
          if (reset) await clientApi.post(API.training.resetAssessment(r.id));
          else await clientApi.delete(API.training.assignment(r.id));
          showToast(reset ? "Assessment attempts reset." : "Assignment removed.", "success");
          refetchProgress();
        } catch (e) {
          showToast(apiError(e, "Action failed."), "error");
        }
      },
    });
  }

  async function saveExtension() {
    if (!extending) return;
    setExtending({ ...extending, saving: true });
    try {
      await clientApi.post(API.training.extendDueDate(extending.row.id),
                           { due_date: extending.due, reason: extending.reason.trim() });
      showToast(`Due date extended for ${extending.row.employee.name}.`, "success");
      setExtending(null);
      refetchProgress();
    } catch (e) {
      showToast(apiError(e, "Could not extend the due date."), "error");
      setExtending(x => x ? { ...x, saving: false } : x);
    }
  }

  if (loading && !course) return <div className="text-[13px] text-[var(--on-variant)] py-10">Loading course…</div>;
  if (error || !course) return <div className="alert alert-error">{error ?? "Course not found."}</div>;

  const tabs: { key: Tab; label: string; icon: string; show: boolean }[] = [
    { key: "details", label: "Details", icon: "ti-info-circle", show: true },
    { key: "materials", label: `Materials (${course.materials?.length ?? 0})`, icon: "ti-files", show: true },
    { key: "assign", label: "Assign", icon: "ti-user-plus", show: canAssign && !course.archived },
    { key: "progress", label: "Progress", icon: "ti-chart-bar", show: true },
  ];

  return (
    <div>
      {dialog}
      <div className="page-header">
        <div>
          <div className="page-title">{course.title}</div>
          <div className="page-sub">
            {[course.category, course.is_mandatory ? "Mandatory" : "Optional",
              course.archived ? "Archived" : course.is_active ? "Active" : "Inactive"].filter(Boolean).join(" · ")}
          </div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/training")}>
            <i className="ti ti-arrow-left" /> Back
          </button>
          {canDelete && !course.archived && (
            <button className="btn btn-ghost" onClick={remove}><i className="ti ti-trash" /> Delete</button>
          )}
        </div>
      </div>

      <div className="tabs">
        {tabs.filter(t => t.show).map(t => (
          <button key={t.key} className={`tab${tab === t.key ? " active" : ""}`} onClick={() => setTab(t.key)}>
            <i className={`ti ${t.icon}`} style={{ marginRight: 5 }} />{t.label}
          </button>
        ))}
      </div>

      {tab === "details" && (
        <CourseDetailsForm course={course} canEdit={canEdit && !course.archived} onSaved={refetch}
                           onContinue={() => setTab("materials")} onClose={() => router.push("/dashboard/training")} />
      )}
      {tab === "materials" && (
        <MaterialsEditor course={course} canEdit={canEdit && !course.archived} onChanged={refetch}
                         onContinue={() => setTab(canAssign && !course.archived ? "assign" : "progress")}
                         continueLabel={canAssign && !course.archived ? "Continue to Assign" : "View Progress"}
                         onClose={() => router.push("/dashboard/training")} />
      )}
      {tab === "assign" && (
        <AssignPanel course={course} onDone={() => setTab("progress")} onClose={() => router.push("/dashboard/training")} />
      )}
      {tab === "progress" && (
        <div className="card card-body">
          {!progress && <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>}
          {progress && progress.length === 0 && (
            <div className="text-[13px] text-[var(--on-variant)] py-4">No one in your scope has this course yet.</div>
          )}
          {progress && progress.length > 0 && (
            <ProgressTable rows={progress} actions={r => (
              <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                {canReset && r.status === "failed" && (
                  <button className="btn btn-ghost" style={{ padding: "3px 8px", fontSize: 12 }}
                          onClick={() => rowAction(r, "reset")}>Reset attempts</button>
                )}
                {canAssign && r.status === "assigned" && !r.started_at && (
                  <button className="btn btn-ghost" style={{ padding: "3px 8px", fontSize: 12 }}
                          onClick={() => rowAction(r, "remove")}>Remove</button>
                )}
                {canAssign && r.status !== "completed" && (
                  <button className="btn btn-ghost" style={{ padding: "3px 8px", fontSize: 12 }}
                          onClick={() => setExtending({ row: r, due: "", reason: "", saving: false })}>Extend due date</button>
                )}
              </div>
            )} />
          )}
        </div>
      )}
      {extending && (
        <Modal title={`Extend due date — ${extending.row.employee.name}`} onClose={() => setExtending(null)}
               closeDisabled={extending.saving} maxWidth="min(440px, 94vw)"
               footer={<>
                 <button className="btn btn-ghost" onClick={() => setExtending(null)} disabled={extending.saving}>Cancel</button>
                 <button className="btn btn-filled" onClick={saveExtension}
                         disabled={extending.saving || !extending.due || !extending.reason.trim()}>
                   {extending.saving ? "Saving…" : "Extend"}
                 </button>
               </>}>
          <p style={{ fontSize: 13, marginBottom: 10 }}>
            Current due date: <b>{extending.row.due_date ?? "none"}</b>.
            {extending.row.blocks_clock_in && " This course blocks clock-in after the due date: a later date lifts the block now. Days already blocked stay recorded."}
          </p>
          <div className="field-group">
            <label className="field-label" htmlFor="ext-due">New due date *</label>
            <input id="ext-due" type="date" className="field-input" value={extending.due}
                   onChange={e => setExtending({ ...extending, due: e.target.value })} />
          </div>
          <div className="field-group" style={{ marginTop: 10 }}>
            <label className="field-label" htmlFor="ext-reason">Reason *</label>
            <textarea id="ext-reason" className="field-input" rows={2} maxLength={500} value={extending.reason}
                      onChange={e => setExtending({ ...extending, reason: e.target.value })} />
          </div>
        </Modal>
      )}
    </div>
  );
}
