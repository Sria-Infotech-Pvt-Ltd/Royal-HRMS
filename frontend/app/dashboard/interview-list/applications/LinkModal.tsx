"use client";

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import {
  fromLocalInput, toLocalInput, type ApplicationFormSummary, type ApplicationLink,
} from "@/lib/applicationForms";
import { apiField, apiMessage } from "./_api";

interface Branch { id: number; branch_name: string; branch_code: string }

export function LinkModal({ link, forms, companyWide, onClose, onSaved }: {
  link: ApplicationLink | null;
  forms: ApplicationFormSummary[];
  companyWide: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { showToast } = useToast();
  const user = useCurrentUser();
  const [branches, setBranches] = useState<Branch[]>([]);
  const [form, setForm] = useState<number | "">(link?.form ?? forms[0]?.id ?? "");
  const [position, setPosition] = useState(link?.position ?? "");
  const [branch, setBranch] = useState<number | "">(link?.branch ?? "");
  const [expires, setExpires] = useState(toLocalInput(link?.expires_at ?? null));
  const [limit, setLimit] = useState(link?.max_submissions != null ? String(link.max_submissions) : "");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<{ field: string; message: string } | null>(null);

  useEffect(() => {
    if (!companyWide || link) return;
    clientApi.get(API.branches.list, { params: { status: "active", page_size: 100 } })
      .then(r => setBranches(r.data?.data?.results ?? []))
      .catch(() => {});
  }, [companyWide, link]);

  async function save() {
    setErr(null);
    if (!link && !form) { setErr({ field: "form", message: "Choose a form." }); return; }
    if (!position.trim()) { setErr({ field: "position", message: "Position is required." }); return; }
    setSaving(true);
    const body: Record<string, unknown> = {
      position: position.trim(),
      expires_at: fromLocalInput(expires),
      max_submissions: limit.trim() ? Number(limit) : null,
    };
    try {
      if (link) {
        await clientApi.patch(API.recruitment.applicationLink(link.id), body);
        showToast("Link updated.", "success");
      } else {
        await clientApi.post(API.recruitment.applicationLinks, { ...body, form, branch: branch || null });
        showToast("Link created. Copy it or download its QR code to share.", "success");
      }
      onSaved();
    } catch (e) {
      setErr({ field: apiField(e), message: apiMessage(e, "The link could not be saved.") });
    } finally {
      setSaving(false);
    }
  }

  const fieldErr = (name: string) => err?.field === name
    ? <div className="field-error-msg" role="alert">{err.message}</div> : null;

  return (
    <Modal title={link ? "Edit application link" : "New application link"} onClose={onClose} closeDisabled={saving}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose} disabled={saving}>Cancel</button>
        <button className="btn btn-filled" onClick={save} disabled={saving}>
          {saving ? <><i className="ti ti-loader-2 spin" /> Saving…</> : link ? "Save" : "Create link"}
        </button>
      </>}>
      {err && !err.field && <div className="alert alert-error" style={{ marginBottom: 12 }}><i className="ti ti-alert-circle" /><div>{err.message}</div></div>}

      <div className="field-group" style={{ marginBottom: 12 }}>
        <label className="field-label" htmlFor="ln-form">Form</label>
        {link ? <div className="field-static">{link.form_name}</div> : (
          <select id="ln-form" className="field-input field-select" value={form}
            onChange={e => setForm(e.target.value ? Number(e.target.value) : "")}>
            <option value="">Select a form…</option>
            {forms.map(f => <option key={f.id} value={f.id}>{f.name} (v{f.version})</option>)}
          </select>
        )}
        {fieldErr("form")}
      </div>

      <div className="field-group" style={{ marginBottom: 12 }}>
        <label className="field-label" htmlFor="ln-position">Position *</label>
        <input id="ln-position" className="field-input" maxLength={200} value={position}
          placeholder="e.g. Sales Executive" onChange={e => setPosition(e.target.value)} />
        <div className="text-xs" style={{ color: "var(--on-variant)" }}>
          Candidates who apply through this link are added with this position.
        </div>
        {fieldErr("position")}
      </div>

      <div className="field-group" style={{ marginBottom: 12 }}>
        <label className="field-label" htmlFor="ln-branch">Branch</label>
        {link ? <div className="field-static">{link.branch_name || "All branches"}</div>
          : companyWide ? (
            <select id="ln-branch" className="field-input field-select" value={branch}
              onChange={e => setBranch(e.target.value ? Number(e.target.value) : "")}>
              <option value="">No branch (company-wide)</option>
              {branches.map(b => <option key={b.id} value={b.id}>{b.branch_name} ({b.branch_code})</option>)}
            </select>
          ) : <div className="field-static"><i className="ti ti-lock" /> {user?.branch || "Your branch"}</div>}
        {fieldErr("branch")}
      </div>

      <div className="field-group-row">
        <div className="field-group" style={{ marginBottom: 12 }}>
          <label className="field-label" htmlFor="ln-expires">Expires (optional)</label>
          <input id="ln-expires" type="datetime-local" className="field-input" value={expires}
            onChange={e => setExpires(e.target.value)} />
          {fieldErr("expires_at")}
        </div>
        <div className="field-group" style={{ marginBottom: 12 }}>
          <label className="field-label" htmlFor="ln-limit">Maximum applications (optional)</label>
          <input id="ln-limit" type="number" min={1} max={100000} className="field-input" value={limit}
            onChange={e => setLimit(e.target.value)} />
          {fieldErr("max_submissions")}
        </div>
      </div>
    </Modal>
  );
}
