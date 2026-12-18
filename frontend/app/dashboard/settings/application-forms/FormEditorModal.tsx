"use client";

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import Modal from "@/components/Modal";
import ApplicationFormFields from "@/components/ApplicationFormFields";
import { useToast } from "@/components/ToastProvider";
import {
  CUSTOM_FIELD_TYPES, hasOptions, moveField, newCustomField, toPublicFields, validateAnswers,
  type Answers, type ApplicationFormDetail, type FieldType, type FormField,
} from "@/lib/applicationForms";
import { apiMessage } from "../../interview-list/applications/_api";

const TYPE_LABELS: Record<FieldType, string> = {
  text: "Short text", textarea: "Long text", number: "Number", date: "Date", dropdown: "Dropdown",
  multiselect: "Multi-select", checkbox: "Checkbox", email: "Email", phone: "Phone", url: "Link", file: "Resume upload",
};

export function FormEditorModal({ formId, canManage, onClose, onSaved }: {
  formId: number | null;
  canManage: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { showToast } = useToast();
  const [loading, setLoading] = useState(true);
  const [detail, setDetail] = useState<ApplicationFormDetail | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [fields, setFields] = useState<FormField[]>([]);
  const [locked, setLocked] = useState<string[]>(["full_name", "email"]);
  const [view, setView] = useState<"edit" | "preview">("edit");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newType, setNewType] = useState<FieldType>("text");
  // Preview state (never sent anywhere).
  const [pvAnswers, setPvAnswers] = useState<Answers>({});
  const [pvResume, setPvResume] = useState<File | null>(null);
  const [pvErrors, setPvErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const defaults = await clientApi.get(API.recruitment.applicationFormDefaults);
        if (cancelled) return;
        setLocked(defaults.data?.data?.locked_fields ?? ["full_name", "email"]);
        if (formId) {
          const res = await clientApi.get(API.recruitment.applicationForm(formId));
          if (cancelled) return;
          const d = res.data.data as ApplicationFormDetail;
          setDetail(d);
          setName(d.name);
          setDescription(d.description);
          setFields(d.fields);
        } else {
          setFields(defaults.data?.data?.fields ?? []);
        }
      } catch (err) {
        if (!cancelled) setError(apiMessage(err, "The form could not be loaded."));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [formId]);

  const readOnly = !canManage;

  function update(index: number, patch: Partial<FormField>) {
    setFields(prev => prev.map((f, i) => {
      if (i !== index) return f;
      const next = { ...f, ...patch };
      if (!next.visible) next.required = false;
      return next;
    }));
  }

  function addField() {
    const label = newLabel.trim();
    if (!label) { setError("Enter a label for the new field."); return; }
    setError("");
    setFields(prev => [...prev, newCustomField(label, newType, prev.map(f => f.key))]);
    setNewLabel("");
  }

  async function saveDraft(): Promise<ApplicationFormDetail | null> {
    if (!name.trim()) { setError("Form name is required."); return null; }
    setError("");
    const body = { name: name.trim(), description, fields };
    const res = detail
      ? await clientApi.put(API.recruitment.applicationForm(detail.id), body)
      : await clientApi.post(API.recruitment.applicationForms, body);
    const saved = res.data.data as ApplicationFormDetail;
    setDetail(saved);
    setFields(saved.fields);
    return saved;
  }

  async function onSave(publish: boolean) {
    setBusy(true);
    try {
      const saved = await saveDraft();
      if (!saved) return;
      if (publish) {
        const unchanged = saved.published_fields && !saved.has_unpublished_changes;
        if (unchanged) {
          showToast("Saved. There were no changes to publish.", "success");
        } else {
          const res = await clientApi.post(API.recruitment.publishApplicationForm(saved.id));
          showToast(res.data?.message ?? "Form published.", "success");
        }
      } else {
        showToast(saved.published_fields ? "Draft saved. Publish to update the live form." : "Draft saved.", "success");
      }
      onSaved();
      onClose();
    } catch (err) {
      setError(apiMessage(err, "The form could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  const publicFields = toPublicFields(fields);
  const title = readOnly ? (detail?.name ?? "Application form") : detail ? `Edit form — ${detail.name}` : "New application form";

  return (
    <Modal title={title} onClose={onClose} size="xl" scrollBody closeDisabled={busy}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose} disabled={busy}>{readOnly ? "Close" : "Cancel"}</button>
        {!readOnly && <>
          <button className="btn btn-outline" onClick={() => onSave(false)} disabled={busy || loading}>Save draft</button>
          <button className="btn btn-filled" onClick={() => onSave(true)} disabled={busy || loading || detail?.is_active === false}
            title={detail?.is_active === false ? "Activate the form before publishing" : undefined}>
            {busy ? <><i className="ti ti-loader-2 spin" /> Saving…</> : <><i className="ti ti-world-upload" /> Save &amp; publish</>}
          </button>
        </>}
      </>}>
      {loading ? <div className="text-center py-10"><i className="ti ti-loader-2 spin text-3xl" /></div> : <>
        {error && <div className="alert alert-error" role="alert" style={{ marginBottom: 12 }}><i className="ti ti-alert-circle" /><div>{error}</div></div>}
        {detail?.version && (
          <div className="alert alert-info" style={{ marginBottom: 12 }}>
            <i className="ti ti-info-circle" />
            <div>Live version: v{detail.version}. Changes here are a draft until you publish; candidates already filling
              in the form are asked to review the new version before their application is accepted.</div>
          </div>
        )}

        <div className="tabs" role="tablist" style={{ marginBottom: 12 }}>
          <button role="tab" aria-selected={view === "edit"} className={`tab${view === "edit" ? " active" : ""}`} onClick={() => setView("edit")}>
            <i className="ti ti-adjustments" /> Fields
          </button>
          <button role="tab" aria-selected={view === "preview"} className={`tab${view === "preview" ? " active" : ""}`} onClick={() => setView("preview")}>
            <i className="ti ti-eye" /> Preview
          </button>
        </div>

        {view === "preview" ? (
          <div style={{ maxWidth: 560, margin: "0 auto" }}>
            <div className="text-sm" style={{ color: "var(--on-variant)", marginBottom: 12 }}>
              This is how candidates see the form. Nothing entered here is saved.
            </div>
            {description && <p className="text-sm" style={{ whiteSpace: "pre-line" }}>{description}</p>}
            <ApplicationFormFields fields={publicFields} answers={pvAnswers}
              onChange={(k, v) => setPvAnswers(p => ({ ...p, [k]: v }))}
              resume={pvResume} onResume={setPvResume} errors={pvErrors} />
            <button className="btn btn-outline" onClick={() => setPvErrors(validateAnswers(publicFields, pvAnswers, pvResume, 5 * 1024 * 1024))}>
              <i className="ti ti-checks" /> Check answers
            </button>
          </div>
        ) : <>
          <div className="field-group-row" style={{ marginBottom: 12 }}>
            <div className="field-group">
              <label className="field-label" htmlFor="fe-name">Form name *</label>
              <input id="fe-name" className="field-input" maxLength={150} value={name} disabled={readOnly}
                onChange={e => setName(e.target.value)} placeholder="e.g. Field Staff Application" />
            </div>
          </div>
          <div className="field-group" style={{ marginBottom: 16 }}>
            <label className="field-label" htmlFor="fe-desc">Description (shown to candidates)</label>
            <textarea id="fe-desc" className="field-input" rows={2} maxLength={2000} value={description} disabled={readOnly}
              onChange={e => setDescription(e.target.value)} />
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr><th style={{ width: 70 }}>Order</th><th>Label</th><th>Type</th><th>Shown</th><th>Required</th><th>Settings</th>{!readOnly && <th />}</tr>
              </thead>
              <tbody>
                {fields.map((f, i) => {
                  const isLocked = locked.includes(f.key);
                  return (
                    <tr key={f.key}>
                      <td>
                        <button className="btn btn-ghost btn-sm" aria-label={`Move ${f.label} up`} disabled={readOnly || i === 0}
                          onClick={() => setFields(prev => moveField(prev, i, -1))}><i className="ti ti-arrow-up" /></button>
                        <button className="btn btn-ghost btn-sm" aria-label={`Move ${f.label} down`} disabled={readOnly || i === fields.length - 1}
                          onClick={() => setFields(prev => moveField(prev, i, 1))}><i className="ti ti-arrow-down" /></button>
                      </td>
                      <td style={{ minWidth: 200 }}>
                        <input className="field-input" aria-label="Field label" maxLength={120} value={f.label} disabled={readOnly}
                          onChange={e => update(i, { label: e.target.value })} />
                        <input className="field-input" aria-label="Help text" placeholder="Help text (optional)" maxLength={300}
                          value={f.help_text} disabled={readOnly} style={{ marginTop: 4, fontSize: ".78rem" }}
                          onChange={e => update(i, { help_text: e.target.value })} />
                      </td>
                      <td className="text-xs">
                        {TYPE_LABELS[f.type]}{f.standard && <div style={{ color: "var(--on-variant)" }}>Standard</div>}
                      </td>
                      <td>
                        <input type="checkbox" aria-label={`Show ${f.label}`} checked={f.visible} disabled={readOnly || isLocked}
                          onChange={e => update(i, { visible: e.target.checked })} />
                      </td>
                      <td>
                        <input type="checkbox" aria-label={`${f.label} is required`} checked={f.required}
                          disabled={readOnly || isLocked || !f.visible}
                          onChange={e => update(i, { required: e.target.checked })} />
                        {isLocked && <div className="text-xs" style={{ color: "var(--on-variant)" }}>Always</div>}
                      </td>
                      <td style={{ minWidth: 180 }}>
                        {hasOptions(f.type) && (
                          <textarea className="field-input" aria-label="Options, one per line" rows={3} disabled={readOnly}
                            value={f.options.join("\n")} placeholder="One option per line"
                            onChange={e => update(i, { options: e.target.value.split("\n") })}
                            onBlur={e => update(i, { options: e.target.value.split("\n").map(o => o.trim()).filter(Boolean) })} />
                        )}
                        {!f.standard && (f.type === "text" || f.type === "textarea") && (
                          <input type="number" className="field-input" aria-label="Maximum length" min={1}
                            max={f.type === "text" ? 500 : 5000} value={f.max_length ?? ""} disabled={readOnly}
                            onChange={e => update(i, { max_length: e.target.value ? Number(e.target.value) : null })}
                            placeholder="Max length" />
                        )}
                        {f.type === "number" && (
                          <div style={{ display: "flex", gap: 4 }}>
                            <input type="number" className="field-input" aria-label="Minimum" placeholder="Min" value={f.min ?? ""}
                              disabled={readOnly} onChange={e => update(i, { min: e.target.value === "" ? null : Number(e.target.value) })} />
                            <input type="number" className="field-input" aria-label="Maximum" placeholder="Max" value={f.max ?? ""}
                              disabled={readOnly} onChange={e => update(i, { max: e.target.value === "" ? null : Number(e.target.value) })} />
                          </div>
                        )}
                      </td>
                      {!readOnly && (
                        <td>
                          {!f.standard && (
                            <button className="btn btn-ghost btn-sm" aria-label={`Remove ${f.label}`}
                              onClick={() => setFields(prev => prev.filter((_, j) => j !== i))}>
                              <i className="ti ti-trash" />
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {!readOnly && (
            <div className="card" style={{ padding: 12, marginTop: 12, display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
              <div className="field-group" style={{ flex: "1 1 220px" }}>
                <label className="field-label" htmlFor="fe-new-label">Add a custom field</label>
                <input id="fe-new-label" className="field-input" maxLength={120} value={newLabel} placeholder="Label, e.g. Preferred shift"
                  onChange={e => setNewLabel(e.target.value)} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); addField(); } }} />
              </div>
              <div className="field-group" style={{ flex: "0 1 160px" }}>
                <label className="field-label" htmlFor="fe-new-type">Type</label>
                <select id="fe-new-type" className="field-input field-select" value={newType}
                  onChange={e => setNewType(e.target.value as FieldType)}>
                  {CUSTOM_FIELD_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </div>
              <button className="btn btn-outline" onClick={addField}><i className="ti ti-plus" /> Add field</button>
            </div>
          )}
          <div className="text-xs" style={{ color: "var(--on-variant)", marginTop: 8 }}>
            Full name and email identify the candidate and are always shown and required. Standard fields can be hidden but not removed.
          </div>
        </>}
      </>}
    </Modal>
  );
}
