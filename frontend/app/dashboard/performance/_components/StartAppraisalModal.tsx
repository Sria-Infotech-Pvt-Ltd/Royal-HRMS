"use client";

// HR "Start appraisal": open the active cycle's reviews up front for everyone, some branches or chosen people. It first shows what
// will happen (how many reviews, how many already exist, who has no manager), and only starts when HR confirms.

import { useT } from "@/hooks/useI18n";
import { useStartAppraisal } from "@/hooks/useStartAppraisal";
import StartAppraisalScope from "./StartAppraisalScope";
import type { ApiCycle } from "@/types/performanceHub";

interface Props {
  cycle: ApiCycle;
  onClose: () => void;
  /** Called after reviews were really created, so the queue and counts refresh. */
  onStarted: () => void;
}

export default function StartAppraisalModal({ cycle, onClose, onStarted }: Props) {
  const t = useT();
  const form = useStartAppraisal(cycle.id);
  const preview = form.preview;
  const close = () => { if (form.result) onStarted(); onClose(); };
  return (
    <div className="modal-overlay open" onClick={event => { if (event.target === event.currentTarget) close(); }}>
      <div className="modal" style={{ width: "min(560px, 95vw)" }}>
        <div className="modal-header">
          <div className="modal-title">{t("Start appraisal")} · {cycle.name}</div>
          <button className="modal-close" onClick={close} aria-label={t("Close")}><i className="ti ti-x" /></button>
        </div>
        <div className="modal-body">
          {form.error && <div className="alert alert-error mb-16">{form.error}</div>}
          {form.result ? (
            <div className="alert alert-success" role="status">
              <i className="ti ti-circle-check" />
              <div>
                <strong>{t("{count} appraisals started.", { count: form.result.created ?? 0 })}</strong>
                <div className="perf-muted">{t("Employees see them in their Appraisals tab and managers in their team list.")}</div>
              </div>
            </div>
          ) : (
            <>
              <p className="perf-muted mb-16">{t("Opens the appraisal for each person now, instead of when they first open it. People who already have one are left as they are.")}</p>
              <StartAppraisalScope
                mode={form.mode} onMode={form.setMode} branchOptions={form.branchOptions} branches={form.branches}
                onToggleBranch={form.toggleBranch} people={form.people} onAddPerson={form.addPerson} onRemovePerson={form.removePerson}
              />
              {preview && (
                <div className="card" style={{ padding: 14 }} aria-live="polite">
                  <strong>{t("{count} appraisals will be opened", { count: preview.to_create })}</strong>
                  <div className="perf-muted">
                    {t("{started} already started · {joining} not joined yet", { started: preview.already_started, joining: preview.not_joined_yet })}
                  </div>
                  {preview.without_manager_count > 0 && (
                    <div className="alert alert-warning" style={{ marginTop: 10 }}>
                      <i className="ti ti-alert-triangle" />
                      <div>
                        {t("{count} people have no manager, so nobody can review them yet:", { count: preview.without_manager_count })}{" "}
                        {preview.without_manager.map(person => `${person.name} (${person.employee_id})`).join(", ")}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={close}>{form.result ? t("Done") : t("Cancel")}</button>
          {!form.result && (
            <button className="btn btn-filled" onClick={form.start} disabled={form.isStarting || form.isLoading || !preview || preview.to_create === 0}>
              {form.isStarting ? t("Starting…") : t("Start appraisals")}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
