"use client";

// Interview List → Application Links & Forms.
// Links: shareable public links (and QR codes) for a position and branch.
// Forms: reusable application forms (company-wide managers only edit them).

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useToast } from "@/components/ToastProvider";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import Modal from "@/components/Modal";
import {
  applicationUrl, LINK_STATUS_META, qrDataUrl, qrFileName,
  type ApplicationFormSummary, type ApplicationLink,
} from "@/lib/applicationForms";
import { FormEditorModal } from "./FormEditorModal";
import { LinkModal } from "./LinkModal";
import { apiMessage } from "./_api";

type Tab = "links" | "forms";

function fmtDateTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}

function QrModal({ link, onClose }: { link: ApplicationLink; onClose: () => void }) {
  const url = applicationUrl(window.location.origin, link.url_path);
  const [src, setSrc] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    qrDataUrl(url).then(setSrc).catch(() => setFailed(true));
  }, [url]);
  return (
    <Modal title={`QR code — ${link.position}`} onClose={onClose}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Close</button>
        <a className="btn btn-filled" href={src || undefined} download={qrFileName(link.position, link.branch_name)}
          aria-disabled={!src} onClick={e => { if (!src) e.preventDefault(); }}>
          <i className="ti ti-download" /> Download PNG
        </a>
      </>}>
      <div style={{ textAlign: "center" }}>
        {failed ? <div className="alert alert-error"><i className="ti ti-alert-circle" /><div>The QR code could not be generated.</div></div>
          : src
            // eslint-disable-next-line @next/next/no-img-element -- generated data URL
            ? <img src={src} alt={`QR code for the ${link.position} application link`} style={{ width: 240, height: 240 }} />
            : <i className="ti ti-loader-2 spin text-3xl" />}
        <div className="text-xs" style={{ wordBreak: "break-all", color: "var(--on-variant)", marginTop: 8 }}>{url}</div>
      </div>
    </Modal>
  );
}

export default function ApplicationLinksPage() {
  const { showToast } = useToast();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const [tab, setTab] = useState<Tab>("links");

  const [links, setLinks] = useState<ApplicationLink[]>([]);
  const [canManageLinks, setCanManageLinks] = useState(false);
  const [companyWide, setCompanyWide] = useState(false);
  const [forms, setForms] = useState<ApplicationFormSummary[]>([]);
  const [canManageForms, setCanManageForms] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [linkModal, setLinkModal] = useState<ApplicationLink | "new" | null>(null);
  const [qrFor, setQrFor] = useState<ApplicationLink | null>(null);
  const [editorFor, setEditorFor] = useState<number | "new" | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [l, f] = await Promise.all([
        clientApi.get(API.recruitment.applicationLinks),
        clientApi.get(API.recruitment.applicationForms),
      ]);
      setLinks(l.data?.data?.results ?? []);
      setCanManageLinks(!!l.data?.data?.can_manage);
      setCompanyWide(!!l.data?.data?.company_wide);
      setForms(f.data?.data?.results ?? []);
      setCanManageForms(!!f.data?.data?.can_manage);
    } catch (err) {
      setError(apiMessage(err, "Application links could not be loaded."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function copyLink(link: ApplicationLink) {
    const url = applicationUrl(window.location.origin, link.url_path);
    try {
      await navigator.clipboard.writeText(url);
      showToast("Link copied.", "success");
    } catch {
      window.prompt("Copy this link:", url);
    }
  }

  async function setLinkActive(link: ApplicationLink, isActive: boolean) {
    try {
      await clientApi.patch(API.recruitment.applicationLink(link.id), { is_active: isActive });
      showToast(isActive ? "Link activated." : "Link deactivated.", "success");
      load();
    } catch (err) {
      showToast(apiMessage(err, "The link could not be updated."), "error");
    }
  }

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

  const publishedForms = forms.filter(f => f.status === "published");

  return (
    <>
      {confirmDialog}
      <div className="page-header">
        <div>
          <div className="page-title">Application Links &amp; Forms</div>
          <div className="page-sub">Share a link or QR code; applications arrive on the Interview List as Pending.</div>
        </div>
        <div className="page-actions" style={{ gap: 10 }}>
          <Link className="btn btn-ghost" href="/dashboard/interview-list"><i className="ti ti-arrow-left" /> Interview List</Link>
          {tab === "links" && canManageLinks && (
            <button className="btn btn-filled" onClick={() => setLinkModal("new")} disabled={!publishedForms.length}
              title={publishedForms.length ? undefined : "Publish a form first"}>
              <i className="ti ti-link-plus" /> New Link
            </button>
          )}
          {tab === "forms" && canManageForms && (
            <button className="btn btn-filled" onClick={() => setEditorFor("new")}>
              <i className="ti ti-plus" /> New Form
            </button>
          )}
        </div>
      </div>

      <div className="tabs" role="tablist" style={{ marginBottom: 16 }}>
        <button role="tab" aria-selected={tab === "links"} className={`tab${tab === "links" ? " active" : ""}`} onClick={() => setTab("links")}>
          <i className="ti ti-link" /> Links
        </button>
        <button role="tab" aria-selected={tab === "forms"} className={`tab${tab === "forms" ? " active" : ""}`} onClick={() => setTab("forms")}>
          <i className="ti ti-forms" /> Forms
        </button>
      </div>

      {error && <div className="alert alert-error" style={{ marginBottom: 16 }}><i className="ti ti-alert-circle" /><div>{error}</div></div>}

      <div className="card">
        <div className="table-wrap">
          {loading ? (
            <div className="text-center py-10"><i className="ti ti-loader-2 spin text-3xl" /></div>
          ) : tab === "links" ? (
            links.length === 0 ? (
              <div className="empty-state">
                <i className="ti ti-link" />
                <h3>No application links yet</h3>
                <p>{publishedForms.length ? "Create a link for a position to start receiving applications."
                  : "Publish an application form first (Forms tab)."}</p>
              </div>
            ) : (
              <table>
                <thead>
                  <tr><th>Position</th><th>Form</th><th>Branch</th><th>Applications</th><th>Expires</th><th>Status</th><th>Actions</th></tr>
                </thead>
                <tbody>
                  {links.map(l => {
                    const meta = LINK_STATUS_META[l.status];
                    return (
                      <tr key={l.id}>
                        <td><strong>{l.position}</strong><div className="text-xs text-[var(--on-variant)]">by {l.created_by_name || "—"}</div></td>
                        <td>{l.form_name}</td>
                        <td>{l.branch_name || <span className="text-xs text-[var(--on-variant)]">All branches</span>}</td>
                        <td>{l.submission_count}{l.max_submissions !== null ? ` / ${l.max_submissions}` : ""}</td>
                        <td className="text-xs">{fmtDateTime(l.expires_at)}</td>
                        <td><span className={`badge ${meta.cls}`}>{meta.label}</span></td>
                        <td>
                          <div className="flex items-center gap-2" style={{ flexWrap: "wrap" }}>
                            <button className="btn btn-ghost btn-sm" onClick={() => copyLink(l)} disabled={!l.url_path}>
                              <i className="ti ti-copy" /> Copy
                            </button>
                            <button className="btn btn-ghost btn-sm" onClick={() => setQrFor(l)} disabled={!l.url_path}>
                              <i className="ti ti-qrcode" /> QR
                            </button>
                            {canManageLinks && (
                              <>
                                <button className="btn btn-ghost btn-sm" onClick={() => setLinkModal(l)}>
                                  <i className="ti ti-pencil" /> Edit
                                </button>
                                {l.is_active ? (
                                  <button className="btn btn-ghost btn-sm" onClick={() => confirm({
                                    title: "Deactivate link", confirmLabel: "Deactivate",
                                    message: <>The link for <b>{l.position}</b> will stop accepting applications. You can activate it again later.</>,
                                    action: () => setLinkActive(l, false),
                                  })}>
                                    <i className="ti ti-player-pause" /> Deactivate
                                  </button>
                                ) : (
                                  <button className="btn btn-ghost btn-sm" onClick={() => setLinkActive(l, true)}>
                                    <i className="ti ti-player-play" /> Activate
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )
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

      {qrFor && <QrModal link={qrFor} onClose={() => setQrFor(null)} />}
      {linkModal && (
        <LinkModal
          link={linkModal === "new" ? null : linkModal}
          forms={publishedForms}
          companyWide={companyWide}
          onClose={() => setLinkModal(null)}
          onSaved={() => { setLinkModal(null); load(); }}
        />
      )}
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
