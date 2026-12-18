"use client";

// Settings → Application Forms: reusable forms for public application links.
// Who may create / edit / activate is decided by the backend (can_manage, can_edit per form);
// everyone who can open this page may view the forms. Links are managed from the Interview List.

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useToast } from "@/components/ToastProvider";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import type { ApplicationFormSummary } from "@/lib/applicationForms";
import { apiMessage } from "../../interview-list/applications/_api";
import { FormEditorModal } from "./FormEditorModal";

export default function ApplicationFormsSettingsPage() {
  const { showToast } = useToast();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();

  const [forms, setForms] = useState<ApplicationFormSummary[]>([]);
  const [canManageForms, setCanManageForms] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editorFor, setEditorFor] = useState<number | "new" | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const f = await clientApi.get(API.recruitment.applicationForms);
      setForms(f.data?.data?.results ?? []);
      setCanManageForms(!!f.data?.data?.can_manage);
    } catch (err) {
      setError(apiMessage(err, "Application forms could not be loaded."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function formAction(form: ApplicationFormSummary, action: "duplicate" | "activate" | "deactivate") {
    try {
      const res = action === "duplicate"
        ? await clientApi.post(API.recruitment.duplicateApplicationForm(form.id))
        : await clientApi.post(API.recruitment.applicationFormStatus(form.id), { is_active: action === "activate" });
      showToast(res.data?.message ?? "Done.", "success");
      load();
    } catch (err) {
      showToast(apiMessage(err, "The form could not be updated."), "error");
    }
  }

  return (
    <>
      {confirmDialog}
      <div className="page-header">
        <div>
          <div className="page-title">Application Forms</div>
          <div className="page-sub">Choose the fields candidates fill in, then publish the form to use it in application links.</div>
        </div>
        <div className="page-actions" style={{ gap: 10 }}>
          <Link className="btn btn-ghost" href="/dashboard/settings"><i className="ti ti-arrow-left" /> Settings</Link>
          <Link className="btn btn-ghost" href="/dashboard/interview-list/applications"><i className="ti ti-link" /> Application Links</Link>
          {canManageForms && (
            <button className="btn btn-filled" onClick={() => setEditorFor("new")}>
              <i className="ti ti-plus" /> New Form
            </button>
          )}
        </div>
      </div>

      {error && <div className="alert alert-error" style={{ marginBottom: 16 }}><i className="ti ti-alert-circle" /><div>{error}</div></div>}

      <div className="card">
        <div className="table-wrap">
          {loading ? (
            <div className="text-center py-10"><i className="ti ti-loader-2 spin text-3xl" /></div>
          ) : forms.length === 0 ? (
            <div className="empty-state">
              <i className="ti ti-forms" />
              <h3>No application forms yet</h3>
              <p>{canManageForms ? "Create a form, choose its fields and publish it." : "Ask an administrator to create and publish a form."}</p>
            </div>
          ) : (
            <table>
              <thead>
                <tr><th>Form</th><th>Status</th><th>Version</th><th>Links</th><th>Applications</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {forms.map(f => (
                  <tr key={f.id}>
                    <td><strong>{f.name}</strong>{f.description && <div className="text-xs text-[var(--on-variant)]">{f.description.slice(0, 80)}</div>}</td>
                    <td>
                      <span className={`badge ${f.status === "published" ? "badge-success" : f.status === "draft" ? "badge-info" : "badge-neutral"}`}>
                        {f.status === "published" ? "Published" : f.status === "draft" ? "Draft" : "Inactive"}
                      </span>
                      {f.has_unpublished_changes && <div className="text-xs" style={{ color: "var(--warn)" }}>Unpublished changes</div>}
                    </td>
                    <td>{f.version ? `v${f.version}` : "—"}</td>
                    <td>{f.link_count ?? 0}</td>
                    <td>{f.application_count ?? 0}</td>
                    <td>
                      <div className="flex items-center gap-2" style={{ flexWrap: "wrap" }}>
                        <button className="btn btn-ghost btn-sm" onClick={() => setEditorFor(f.id)}>
                          <i className={`ti ${f.can_edit ? "ti-pencil" : "ti-eye"}`} /> {f.can_edit ? "Edit" : "View"}
                        </button>
                        {canManageForms && (
                          <>
                            <button className="btn btn-ghost btn-sm" onClick={() => formAction(f, "duplicate")}>
                              <i className="ti ti-copy" /> Duplicate
                            </button>
                            {f.can_edit && (f.is_active ? (
                              <button className="btn btn-ghost btn-sm" onClick={() => confirm({
                                title: "Deactivate form", confirmLabel: "Deactivate",
                                message: <>All links that use <b>{f.name}</b> will stop accepting applications until the form is activated again.</>,
                                action: () => formAction(f, "deactivate"),
                              })}>
                                <i className="ti ti-player-pause" /> Deactivate
                              </button>
                            ) : (
                              <button className="btn btn-ghost btn-sm" onClick={() => formAction(f, "activate")}>
                                <i className="ti ti-player-play" /> Activate
                              </button>
                            ))}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {editorFor && (
        <FormEditorModal
          formId={editorFor === "new" ? null : editorFor}
          canManage={editorFor === "new" ? canManageForms : !!forms.find(f => f.id === editorFor)?.can_edit}
          onClose={() => setEditorFor(null)}
          onSaved={load}
        />
      )}
    </>
  );
}
