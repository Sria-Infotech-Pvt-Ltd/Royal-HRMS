"use client";

// Before a cycle starts: who is eligible under its rules, who has no reviewer, who already has an open appraisal in
// another active cycle, and which template each person gets. Launching creates one appraisal per eligible employee and
// tells each of them; running it again on an active cycle adds only the newly eligible.

import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { useCyclePreview } from "@/hooks/useCyclePreview";
import { useT } from "@/hooks/useI18n";
import type { ApiCycle } from "@/types/performanceHub";

interface Props {
  cycle: ApiCycle;
  onClose: () => void;
  onLaunched: () => void;
}

export default function CyclePreviewModal({ cycle, onClose, onLaunched }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const preview = useCyclePreview(cycle.id);
  const data = preview.data;
  const toAdd = data ? data.eligible_count - data.already_in_cycle_count : 0;

  const launch = async () => {
    const added = await preview.launch();
    if (added === null) return;
    showToast(t("{count} appraisals added to {name}.", { count: added, name: cycle.name }), "success");
    onLaunched();
  };

  return (
    <Modal
      title={<h2 className="modal-title">{cycle.status === "draft" ? t("Launch {name}", { name: cycle.name }) : t("Add newly eligible to {name}", { name: cycle.name })}</h2>}
      onClose={onClose} size="lg" closeDisabled={preview.isLaunching} scrollBody
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={preview.isLaunching}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={launch} disabled={!data || preview.isLaunching || (cycle.status !== "draft" && toAdd <= 0)}>
            {preview.isLaunching ? t("Launching…") : cycle.status === "draft" ? t("Launch cycle") : t("Add {count} employees", { count: toAdd })}
          </button>
        </>
      }
    >
      {preview.error && <div className="alert alert-error mb-16" role="alert">{preview.error}</div>}
      {preview.isLoading ? <p className="perf-muted">{t("Working out who is eligible…")}</p> : !data ? (
        <div className="alert alert-error">{preview.loadError || t("The eligibility preview could not be loaded.")}</div>
      ) : (
        <div className="perf-stack">
          <div className="request-summary">
            <div className="request-fact"><small>{t("ELIGIBLE")}</small><b>{data.eligible_count}</b></div>
            <div className="request-fact"><small>{t("NEW APPRAISALS")}</small><b>{toAdd}</b></div>
            <div className="request-fact"><small>{t("ALREADY IN THIS CYCLE")}</small><b>{data.already_in_cycle_count}</b></div>
            <div className="request-fact"><small>{t("WITHOUT A REVIEWER")}</small><b>{data.without_reviewer_count}</b></div>
          </div>
          {data.without_reviewer_count > 0 && <div className="alert alert-info">{t("Employees without a reporting manager are flagged to HR, who assigns their reviewer from the Review queue.")}</div>}
          {data.conflicts.length > 0 && (
            <div className="pay-callout">
              <b>{t("Left out: already in another active cycle")}</b>
              <p>{data.conflicts.map(item => t("{name} ({code}) in {cycle}", { name: item.name, code: item.employee_code, cycle: item.cycle })).join("; ")}</p>
            </div>
          )}
          {data.employees.length === 0 ? <p className="perf-muted">{t("Nobody matches this cycle's eligibility rules.")}</p> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t("Employee")}</th><th>{t("Department")}</th><th>{t("Type")}</th><th>{t("Reviewer")}</th><th>{t("Template")}</th></tr></thead>
                <tbody>
                  {data.employees.map(person => (
                    <tr key={person.id}>
                      <td><strong>{person.name}</strong><span className="perf-muted"> · {person.employee_code}</span>{person.already_in_cycle && <span className="badge badge-neutral">{t("Already added")}</span>}</td>
                      <td>{person.department || "—"}</td>
                      <td>{person.employee_type || "—"}</td>
                      <td>{person.reviewer || <span className="badge badge-error">{t("None")}</span>}</td>
                      <td>{person.template || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {data.truncated && <p className="perf-muted">{t("Showing the first {shown} of {total} eligible employees.", { shown: data.employees.length, total: data.eligible_count })}</p>}
        </div>
      )}
    </Modal>
  );
}
